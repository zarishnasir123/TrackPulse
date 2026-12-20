from django import forms
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.views.decorators.debug import sensitive_variables

from accounts.models import User
from accounts.permissions import require_roles
from core.api import api_methods, error_response, form_data, paginate
from orders.delivery_actions import execute_delivery_action
from orders.delivery_verification import VerificationError
from tracking.geofence import ArrivalLocationError
from orders.lifecycle import ACTIVE_DELIVERY_STATUSES, InvalidDeliveryTransition
from orders.models import Delivery
from orders.selectors import deliveries_for_rider

from .forms import LocationEvidenceForm
from .selectors import serialize_delivery_history_event, serialize_rider_delivery


class CompleteDeliveryForm(LocationEvidenceForm):
    otp = forms.RegexField(
        regex=r"\A[0-9]{6}\Z", max_length=6, strip=False,
        error_messages={"invalid": "Enter a six-digit verification code."},
    )


ACTION_FORMS = {
    "arrive-pickup": LocationEvidenceForm,
    "arrive-dropoff": LocationEvidenceForm,
    "complete": CompleteDeliveryForm,
}


def _not_found():
    return error_response("resource_not_found", "Resource not found.", status=404)


@api_methods("GET")
@require_roles(User.Role.RIDER)
def active_delivery(request):
    delivery = deliveries_for_rider(request.user).filter(status__in=ACTIVE_DELIVERY_STATUSES).first()
    return JsonResponse({"delivery": serialize_rider_delivery(delivery) if delivery else None})


@api_methods("GET")
@require_roles(User.Role.RIDER)
def list_deliveries(request):
    return paginate(request, deliveries_for_rider(request.user), serialize_rider_delivery)


@api_methods("GET")
@require_roles(User.Role.RIDER)
def delivery_detail(request, delivery_id, *, history=False):
    try:
        delivery = deliveries_for_rider(request.user).get(pk=delivery_id)
    except Delivery.DoesNotExist:
        return _not_found()

    if history:
        events = delivery.status_history.filter(delivery__assigned_rider__user_id=request.user.pk)
        return paginate(request, events, serialize_delivery_history_event)
    return JsonResponse({"delivery": serialize_rider_delivery(delivery)})


@api_methods("POST")
@require_roles(User.Role.RIDER)
@sensitive_variables("data")
def delivery_action(request, delivery_id, *, action):
    data, error = form_data(request, ACTION_FORMS.get(action, forms.Form), allow_empty=True)
    if error is not None:
        return error

    try:
        delivery, distance = execute_delivery_action(delivery_id, action, actor=request.user, **data)
    except (Delivery.DoesNotExist, PermissionDenied):
        return _not_found()
    except VerificationError as exc:
        return error_response(exc.code, str(exc), status=exc.status, fields=exc.fields)
    except ArrivalLocationError as exc:
        return error_response(exc.code, exc.message, status=409, fields=exc.fields)
    except InvalidDeliveryTransition as exc:
        return error_response("invalid_delivery_transition", str(exc), status=409)

    result = {"delivery": serialize_rider_delivery(delivery)}
    if distance is not None:
        result["distance_meters"] = distance
    return JsonResponse(result)
