from functools import wraps

from django import forms
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from accounts.models import User
from accounts.permissions import require_roles
from core.api import api_methods, error_response, form_data, paginate, validate_form
from tracking.forms import LocationEvidenceForm
from tracking.geofence import ArrivalLocationError
from tracking.selectors import serialize_rider_delivery

from .delivery_exceptions import (
    DeliveryConflict,
    cancel_customer_delivery,
    confirm_delivery_return,
    report_delivery_exception,
    resolve_delivery_exception,
    serialize_delivery_exception,
    start_delivery_return,
)
from .lifecycle import InvalidDeliveryTransition
from .models import Delivery, DeliveryException
from .selectors import serialize_delivery


class CancelDeliveryForm(forms.Form):
    reason = forms.CharField(max_length=500, required=False)


class ReportExceptionForm(forms.Form):
    reason_code = forms.ChoiceField(choices=DeliveryException.Reason.choices)
    description = forms.CharField(max_length=500, required=False)


class ResolveExceptionForm(forms.Form):
    action = forms.ChoiceField(choices=[
        (action, label) for action, label in DeliveryException.Action.choices
        if action != DeliveryException.Action.CANCEL
    ])
    reason = forms.CharField(max_length=500, required=False)


class ExceptionFilters(forms.Form):
    status = forms.ChoiceField(
        choices=[("ALL", "All exceptions"), *DeliveryException.Status.choices],
        required=False,
    )


class HandoverConfirmationField(forms.Field):
    def clean(self, value):
        if value is not True:
            raise forms.ValidationError("Confirm that the parcel has been handed over.")
        return value


class ConfirmReturnForm(LocationEvidenceForm):
    handover_confirmed = HandoverConfirmationField()


def delivery_write_errors(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except (Delivery.DoesNotExist, DeliveryException.DoesNotExist, PermissionDenied):
            return error_response("resource_not_found", "Resource not found.", status=404)
        except DeliveryConflict as exc:
            return error_response(exc.code, str(exc), status=409)
        except InvalidDeliveryTransition as exc:
            return error_response("invalid_delivery_transition", str(exc), status=409)
        except ArrivalLocationError as exc:
            return error_response(exc.code, exc.message, status=409, fields=exc.fields)
    return wrapped


@api_methods("POST")
@require_roles(User.Role.CUSTOMER)
@delivery_write_errors
def cancel_delivery(request, delivery_id):
    data, error = form_data(request, CancelDeliveryForm, allow_empty=True)
    if error is not None:
        return error
    delivery = cancel_customer_delivery(delivery_id, actor=request.user, **data)
    return JsonResponse({"delivery": serialize_delivery(delivery)})


@api_methods("POST")
@require_roles(User.Role.RIDER)
@delivery_write_errors
def report_exception(request, delivery_id):
    data, error = form_data(request, ReportExceptionForm)
    if error is not None:
        return error
    delivery, exception = report_delivery_exception(delivery_id, actor=request.user, **data)
    return JsonResponse({
        "delivery": serialize_rider_delivery(delivery),
        "exception": serialize_delivery_exception(exception),
    }, status=201)


@api_methods("GET")
@require_roles(User.Role.DISPATCHER)
def list_exceptions(request):
    filters, error = validate_form(ExceptionFilters(request.GET))
    if error is not None:
        return error

    status = filters["status"] or DeliveryException.Status.OPEN
    exceptions = DeliveryException.objects.select_related("delivery", "reported_by")
    if status != "ALL":
        exceptions = exceptions.filter(resolution_status=status)
    return paginate(request, exceptions, serialize_delivery_exception)


@api_methods("POST")
@require_roles(User.Role.DISPATCHER)
@delivery_write_errors
def resolve_exception(request, exception_id):
    data, error = form_data(request, ResolveExceptionForm)
    if error is not None:
        return error
    delivery, exception = resolve_delivery_exception(exception_id, actor=request.user, **data)
    return JsonResponse({
        "delivery": serialize_delivery(delivery),
        "exception": serialize_delivery_exception(exception),
    })


@api_methods("POST")
@require_roles(User.Role.RIDER)
@delivery_write_errors
def start_return(request, delivery_id):
    _, error = form_data(request, forms.Form, allow_empty=True)
    if error is not None:
        return error
    delivery = start_delivery_return(delivery_id, actor=request.user)
    return JsonResponse({"delivery": serialize_rider_delivery(delivery)})


@api_methods("POST")
@require_roles(User.Role.RIDER)
@delivery_write_errors
def confirm_return(request, delivery_id):
    data, error = form_data(request, ConfirmReturnForm)
    if error is not None:
        return error
    delivery, distance = confirm_delivery_return(delivery_id, actor=request.user, **data)
    return JsonResponse({"delivery": serialize_rider_delivery(delivery), "distance_meters": distance})


@never_cache
@require_safe
def dispatcher_dashboard(request):
    return render(request, "tracking/dispatcher_dashboard.html")
