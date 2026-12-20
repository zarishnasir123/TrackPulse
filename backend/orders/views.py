from django import forms
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_safe

from accounts.models import User
from accounts.permissions import require_roles
from core.api import api_methods, error_response, form_data, paginate

from .delivery_verification import VerificationError, generate_delivery_verification
from .forms import OrderFilterForm, OrderForm
from .models import Delivery, Order
from .selectors import count_orders, serialize_order
from .services import OrderNotCancellable, cancel_order, create_order, get_customer_orders, get_order_details


def _not_found():
    return error_response("resource_not_found", "Resource not found.", status=404)


@api_methods("GET", "POST")
@require_roles(User.Role.CUSTOMER)
def orders(request):
    if request.method == "POST":
        data, error = form_data(request, OrderForm)
        if error is not None:
            return error
        order = create_order(request.user, data)
        return JsonResponse({"order": serialize_order(order)}, status=201)

    filters = OrderFilterForm(request.GET)
    if not filters.is_valid():
        return error_response(
            "validation_error",
            "Invalid order filters.",
            status=400,
            fields={field: list(errors) for field, errors in filters.errors.items()},
        )
    return paginate(request, get_customer_orders(request.user, **filters.cleaned_data), serialize_order)


@api_methods("GET")
@require_roles(User.Role.CUSTOMER)
def order_summary(request):
    return JsonResponse(count_orders(request.user))


@api_methods("GET")
@require_roles(User.Role.CUSTOMER)
def order_details(request, order_id):
    try:
        order = get_order_details(request.user, order_id)
    except Order.DoesNotExist:
        return _not_found()
    return JsonResponse({"order": serialize_order(order, include_history=True)})


@api_methods("POST")
@require_roles(User.Role.CUSTOMER)
def order_cancel(request, order_id):
    try:
        order = cancel_order(request.user, order_id)
    except (Order.DoesNotExist, Delivery.DoesNotExist):
        return _not_found()
    except OrderNotCancellable:
        return error_response(
            "order_not_cancellable", "Only deliveries awaiting parcel pickup can be cancelled.", status=409
        )
    return JsonResponse({"order": serialize_order(order)})


@never_cache
@require_safe
def customer_dashboard(request):
    return render(request, "tracking/customer_dashboard.html")


@api_methods("POST")
@require_roles(User.Role.CUSTOMER)
@sensitive_variables("otp", "verification")
def generate_verification(request, delivery_id):
    _, error = form_data(request, forms.Form, allow_empty=True)
    if error is not None:
        return error
    try:
        verification, otp = generate_delivery_verification(delivery_id, actor=request.user)
    except Delivery.DoesNotExist:
        return _not_found()
    except VerificationError as exc:
        return error_response(exc.code, str(exc), status=exc.status, fields=exc.fields)

    return JsonResponse({"verification": {
        "id": verification.pk,
        "otp": otp,
        "expires_at": verification.expires_at,
        "max_attempts": verification.max_attempts,
    }}, status=201)
