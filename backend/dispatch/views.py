from django import forms
from django.http import JsonResponse

from accounts.models import RiderProfile, User
from accounts.permissions import require_roles
from core.api import api_methods, error_response, form_data, paginate, validate_form
from orders.models import Delivery
from orders.selectors import orders_with_delivery, serialize_order
from tracking.routing import GraphUnavailable, OutsideServiceArea, RouteNotFound, RoutingService
from tracking.selectors import riders_with_latest_location, serialize_rider

from .models import DispatchJob
from .rider_search import RiderRankingService
from .selectors import dispatch_jobs, serialize_attempt, serialize_job
from .services import DispatchConflict, retry_dispatch_job


class DispatchOrderFilters(forms.Form):
    status = forms.ChoiceField(
        choices=[("ALL", "All statuses"), *Delivery.Status.choices], required=False
    )
    customer_id = forms.IntegerField(min_value=1, max_value=2**63 - 1, required=False)


class DispatchRiderFilters(forms.Form):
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
    status = filters["status"] or Delivery.Status.PLACED
    if status != "ALL":
        queryset = queryset.filter(delivery__status=status)
    if filters["customer_id"] is not None:
        queryset = queryset.filter(customer_id=filters["customer_id"])
    return paginate(request, queryset, serialize_order)


@api_methods("GET")
@require_roles(User.Role.DISPATCHER, User.Role.ADMIN)
def riders(request):
    filters, error = validate_form(DispatchRiderFilters(request.GET))
    if error is not None:
        return error

    queryset = riders_with_latest_location()
    if filters["is_online"] is not None:
        queryset = queryset.filter(is_online=filters["is_online"])
    if filters["availability_status"]:
        queryset = queryset.filter(availability_status=filters["availability_status"])
    if filters["vehicle_type"]:
        queryset = queryset.filter(vehicle_type=filters["vehicle_type"])
    return paginate(request, queryset, serialize_rider)


class RoutePreviewForm(forms.Form):
    origin_latitude = forms.DecimalField(min_value=-90, max_value=90, max_digits=9, decimal_places=6)
    origin_longitude = forms.DecimalField(min_value=-180, max_value=180, max_digits=9, decimal_places=6)
    destination_latitude = forms.DecimalField(min_value=-90, max_value=90, max_digits=9, decimal_places=6)
    destination_longitude = forms.DecimalField(min_value=-180, max_value=180, max_digits=9, decimal_places=6)


def _geospatial_error(error):
    if isinstance(error, OutsideServiceArea):
        return error_response("outside_service_area", "Location is outside the supported service area.", status=400)
    if isinstance(error, RouteNotFound):
        return error_response("route_not_found", "A drivable route could not be found.", status=422)
    return error_response("road_graph_unavailable", "The prepared road network is unavailable.", status=503)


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
        return _geospatial_error(exc)
    return JsonResponse({"delivery_id": delivery.pk, **result})


@api_methods("POST")
@require_roles(User.Role.DISPATCHER)
def route_preview(request):
    data, error = form_data(request, RoutePreviewForm)
    if error is not None:
        return error

    origin = (float(data["origin_latitude"]), float(data["origin_longitude"]))
    destination = (float(data["destination_latitude"]), float(data["destination_longitude"]))
    try:
        route = RoutingService().route(origin, destination)
    except (OutsideServiceArea, RouteNotFound, GraphUnavailable) as exc:
        return _geospatial_error(exc)
    return JsonResponse(route.as_dict())


class DispatchJobFilters(forms.Form):
    status = forms.ChoiceField(choices=DispatchJob.Status.choices, required=False)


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
    return paginate(request, queryset, serialize_job)


@api_methods("GET")
@require_roles(User.Role.DISPATCHER)
def job_detail(request, job_id):
    try:
        job = dispatch_jobs().get(pk=job_id)
    except DispatchJob.DoesNotExist:
        return _job_not_found()
    last_intervention = job.interventions.values("actor_id", "reason", "created_at").first()
    return JsonResponse({"job": serialize_job(job), "last_intervention": last_intervention})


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
    except DispatchConflict:
        return error_response(
            "dispatch_conflict", "Only escalated jobs for placed deliveries can be retried.", status=409
        )
    return JsonResponse({"job": serialize_job(job)})
