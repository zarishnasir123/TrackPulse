from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from accounts.models import User
from accounts.permissions import require_roles
from analytics.forms import PeriodForm
from analytics.selectors import rider_days, rider_performance
from core.api import api_methods, error_response, form_data, validate_form, validation_error
from events.producer import PublishError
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
        position = services.report_rider_location(request.user, **data)
    except services.StaleLocation as exc:
        return error_response("stale_location", str(exc), status=409)
    except services.FutureLocation as exc:
        return validation_error({"recorded_at": [str(exc)]})
    except PublishError:
        return error_response(
            "location_not_accepted", "The location could not be accepted right now. Send it again.", status=503,
        )
    # 202: Kafka has the reading, and the tracking consumer will store it in a moment.
    return JsonResponse({"location": serialize_location(position)}, status=202)


@api_methods("GET")
@require_roles(User.Role.RIDER)
def own_performance(request):
    period, error = validate_form(PeriodForm(request.GET))
    if error is not None:
        return error
    rider = services.get_rider_profile(request.user)
    return JsonResponse({
        **period,
        "performance": rider_performance(**period, rider_id=rider.pk)[0],
        "days": rider_days(**period, rider_id=rider.pk),
    })


@never_cache
@require_safe
def rider_dashboard(request):
    return render(request, "tracking/rider_dashboard.html", {
        "poll_interval_ms": str(settings.TRACKPULSE_RIDER_OFFER_POLL_SECONDS * 1000),
        "exception_reason_choices": DeliveryException.Reason.choices,
    })
