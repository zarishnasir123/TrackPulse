from django import forms

from accounts.models import RiderProfile, User
from accounts.permissions import require_roles
from core.api import api_methods, paginate, validate_form
from orders.models import Delivery
from orders.selectors import orders_with_delivery, serialize_order
from tracking.selectors import riders_with_latest_location, serialize_rider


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
