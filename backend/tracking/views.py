from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from accounts.models import User
from accounts.permissions import require_roles
from core.api import api_methods, error_response, form_data, validation_error
from orders.models import DeliveryException

from . import services
from .forms import RiderLocationForm, RiderProfileForm
from .selectors import serialize_location, serialize_rider


@api_methods("GET", "PATCH")
@require_roles(User.Role.RIDER)
def rider_profile(request):
    if request.method == "PATCH":
        data, error = form_data(request, RiderProfileForm)
        if error is not None:
            return error
        rider = services.update_vehicle_type(request.user, data["vehicle_type"])
    else:
        rider = services.get_rider_profile(request.user)
    return JsonResponse({"rider": serialize_rider(rider)})


@api_methods("POST")
@require_roles(User.Role.RIDER)
def go_online(request):
    rider = services.set_rider_online(request.user, is_online=True)
    return JsonResponse({"rider": serialize_rider(rider)})


@api_methods("POST")
@require_roles(User.Role.RIDER)
def go_offline(request):
    rider = services.set_rider_online(request.user, is_online=False)
    return JsonResponse({"rider": serialize_rider(rider)})


@api_methods("POST")
@require_roles(User.Role.RIDER)
def rider_location(request):
    data, error = form_data(request, RiderLocationForm)
    if error is not None:
        return error
    try:
        location = services.record_rider_location(request.user, **data)
    except services.StaleLocation as exc:
        return error_response("stale_location", str(exc), status=409)
    except services.FutureLocation as exc:
        return validation_error({"recorded_at": [str(exc)]})
    return JsonResponse({"location": serialize_location(location)}, status=201)


@never_cache
@require_safe
def rider_dashboard(request):
    return render(request, "tracking/rider_dashboard.html", {
        "poll_interval_ms": str(settings.TRACKPULSE_RIDER_OFFER_POLL_SECONDS * 1000),
        "exception_reason_choices": DeliveryException.Reason.choices,
    })
