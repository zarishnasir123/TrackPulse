from django import forms
from django.http import JsonResponse

from accounts.models import RiderProfile, User
from analytics.selectors import period
from accounts.permissions import require_roles
from core.api import api_methods, error_response, form_data, paginate, validate_form
from orders.models import Delivery, DeliveryStatusHistory
from orders.selectors import STATUS_GROUPS, orders_with_delivery, search_orders, serialize_order
from tracking.route_views import geospatial_error, route_response
from tracking.routing import GraphUnavailable, OutsideServiceArea
from tracking.selectors import active_riders, serialize_riders

from .models import DispatchJob
from .rider_search import RiderRankingService
from .selectors import dispatch_jobs, serialize_attempt, serialize_job, serialize_job_detail
from .services import DispatchConflict, retry_dispatch_job


ORDERINGS = {
    "created_at": ("created_at", "pk"),
    "-created_at": ("-created_at", "-pk"),
    "status": ("delivery__status", "-created_at", "-pk"),
    "-status": ("-delivery__status", "-created_at", "-pk"),
    "customer": ("customer__username", "-created_at", "-pk"),
    "-customer": ("-customer__username", "-created_at", "-pk"),
}


class DispatchOrderFilters(forms.Form):
    status = forms.ChoiceField(
        choices=[("ALL", "All statuses"), *Delivery.Status.choices], required=False
    )
    group = forms.ChoiceField(choices=(("active", "Active"), ("finished", "Finished")), required=False)
    customer_id = forms.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    rider_id = forms.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    search = forms.CharField(max_length=100, required=False)
    created_from = forms.DateField(required=False)
    created_to = forms.DateField(required=False)
    ordering = forms.ChoiceField(choices=[(name, name) for name in ORDERINGS], required=False)


class DispatchRiderFilters(forms.Form):
    search = forms.CharField(max_length=100, required=False)
    is_online = forms.TypedChoiceField(
        choices=(("true", "Online"), ("false", "Offline")),
        coerce=lambda value: value == "true",
        empty_value=None,
        required=False,
    )
    availability_status = forms.ChoiceField(
        choices=RiderProfile.AvailabilityStatus.choices,
        required=False,
    )
    vehicle_type = forms.ChoiceField(choices=RiderProfile.VehicleType.choices, required=False)


@api_methods("GET")
@require_roles(User.Role.DISPATCHER, User.Role.ADMIN)
def orders(request):
    filters, error = validate_form(DispatchOrderFilters(request.GET))
    if error is not None:
        return error

    queryset = orders_with_delivery()
    if filters["group"]:
        queryset = queryset.filter(delivery__status__in=STATUS_GROUPS[filters["group"]])
    else:
        status = filters["status"] or Delivery.Status.PLACED
        if status != "ALL":
            queryset = queryset.filter(delivery__status=status)
    if filters["customer_id"] is not None:
        queryset = queryset.filter(customer_id=filters["customer_id"])
    if filters["rider_id"] is not None:
        queryset = queryset.filter(delivery__assigned_rider_id=filters["rider_id"])
    if filters["created_from"] is not None:
        queryset = queryset.filter(created_at__gte=period(filters["created_from"], filters["created_from"])[0])
    if filters["created_to"] is not None:
        queryset = queryset.filter(created_at__lt=period(filters["created_to"], filters["created_to"])[1])
    if filters["search"]:
        queryset = search_orders(queryset, filters["search"])
    return paginate(request, queryset.order_by(*ORDERINGS[filters["ordering"] or "-created_at"]), serialize_order)


@api_methods("GET")
@require_roles(User.Role.DISPATCHER, User.Role.ADMIN)
def order_detail(request, order_id):
    order = orders_with_delivery().prefetch_related("delivery__status_history").filter(pk=order_id).first()
    if order is None:
        return error_response("resource_not_found", "Resource not found.", status=404)
    jobs = order.delivery.dispatch_jobs.order_by("-created_at", "-pk").values_list("pk", flat=True)
    return JsonResponse({"order": serialize_order(order, include_history=True), "dispatch_job_ids": list(jobs)})


@api_methods("GET")
@require_roles(User.Role.DISPATCHER, User.Role.ADMIN)
def delivery_activity(request):
    """The status changes of all deliveries, newest first."""
    changes = DeliveryStatusHistory.objects.select_related("delivery").order_by("-created_at", "-pk")
    return paginate(request, changes, lambda change: {
        "id": change.pk,
        "order_id": change.delivery.order_id,
        "delivery_id": change.delivery_id,
        "previous_status": change.previous_status,
        "new_status": change.new_status,
        "source": change.source,
        "created_at": change.created_at,
    })


@api_methods("GET")
@require_roles(User.Role.DISPATCHER, User.Role.ADMIN)
def riders(request):
    filters, error = validate_form(DispatchRiderFilters(request.GET))
    if error is not None:
        return error

    queryset = active_riders()
    if filters["search"]:
        queryset = queryset.filter(user__username__icontains=filters["search"])
    if filters["is_online"] is not None:
        queryset = queryset.filter(is_online=filters["is_online"])
    if filters["availability_status"]:
        queryset = queryset.filter(availability_status=filters["availability_status"])
    if filters["vehicle_type"]:
        queryset = queryset.filter(vehicle_type=filters["vehicle_type"])
    return paginate(request, queryset, serialize_riders, whole_page=True)


@api_methods("GET")
@require_roles(User.Role.DISPATCHER)
def delivery_candidates(request, delivery_id):
    delivery = Delivery.objects.select_related("order").filter(pk=delivery_id).first()
    if delivery is None:
        return error_response("resource_not_found", "Resource not found.", status=404)

    pickup = (float(delivery.order.pickup_latitude), float(delivery.order.pickup_longitude))
    try:
        result = RiderRankingService().rank_for_pickup(pickup)
    except (OutsideServiceArea, GraphUnavailable) as exc:
        return geospatial_error(exc)
    return JsonResponse({"delivery_id": delivery.pk, **result})


@api_methods("POST")
@require_roles(User.Role.DISPATCHER)
def route_preview(request):
    return route_response(request)


class DispatchJobFilters(forms.Form):
    status = forms.ChoiceField(choices=DispatchJob.Status.choices, required=False)
    group = forms.ChoiceField(choices=(("open", "Open"),), required=False)
    order_id = forms.IntegerField(min_value=1, max_value=2**63 - 1, required=False)


class DispatchRetryForm(forms.Form):
    reason = forms.CharField(max_length=500)


def _job_not_found():
    return error_response("resource_not_found", "Dispatch job not found.", status=404)


@api_methods("GET")
@require_roles(User.Role.DISPATCHER)
def jobs(request):
    filters, error = validate_form(DispatchJobFilters(request.GET))
    if error is not None:
        return error
    queryset = dispatch_jobs()
    if filters["status"]:
        queryset = queryset.filter(status=filters["status"])
    if filters["group"] == "open":
        queryset = queryset.exclude(status__in=(DispatchJob.Status.ASSIGNED, DispatchJob.Status.CANCELLED))
    if filters["order_id"] is not None:
        queryset = queryset.filter(delivery__order_id=filters["order_id"])
    return paginate(request, queryset, serialize_job)


@api_methods("GET")
@require_roles(User.Role.DISPATCHER)
def job_detail(request, job_id):
    try:
        job = dispatch_jobs(include_rider_details=True).get(pk=job_id)
    except DispatchJob.DoesNotExist:
        return _job_not_found()
    return JsonResponse(serialize_job_detail(job))


@api_methods("GET")
@require_roles(User.Role.DISPATCHER)
def job_attempts(request, job_id):
    try:
        job = DispatchJob.objects.only("id").get(pk=job_id)
    except DispatchJob.DoesNotExist:
        return _job_not_found()
    attempts = job.attempts.order_by("attempt_number")
    return paginate(request, attempts, serialize_attempt)


@api_methods("GET")
@require_roles(User.Role.DISPATCHER)
def escalated_jobs(request):
    queryset = dispatch_jobs().filter(status=DispatchJob.Status.ESCALATED)
    return paginate(request, queryset, serialize_job)


@api_methods("POST")
@require_roles(User.Role.DISPATCHER)
def retry_job(request, job_id):
    data, error = form_data(request, DispatchRetryForm)
    if error is not None:
        return error
    try:
        job = retry_dispatch_job(job_id, actor=request.user, reason=data["reason"])
    except DispatchJob.DoesNotExist:
        return _job_not_found()
    except DispatchConflict as exc:
        return error_response("dispatch_conflict", str(exc), status=409)
    return JsonResponse({"job": serialize_job(job)}, status=202)
