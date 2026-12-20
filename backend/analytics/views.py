from django.http import JsonResponse

from accounts.models import User
from accounts.permissions import require_roles
from core.api import api_methods, validate_form

from . import selectors
from .forms import PeriodForm


@api_methods("GET")
@require_roles(User.Role.DISPATCHER, User.Role.ADMIN)
def overview(request):
    return JsonResponse(selectors.overview())


@api_methods("GET")
@require_roles(User.Role.DISPATCHER, User.Role.ADMIN)
def daily(request):
    period, error = validate_form(PeriodForm(request.GET))
    if error is not None:
        return error
    return JsonResponse(selectors.daily(**period))


@api_methods("GET")
@require_roles(User.Role.DISPATCHER, User.Role.ADMIN)
def riders(request):
    period, error = validate_form(PeriodForm(request.GET))
    if error is not None:
        return error
    return JsonResponse({**period, "riders": selectors.rider_performance(**period)})


@api_methods("GET")
@require_roles(User.Role.DISPATCHER, User.Role.ADMIN)
def activity(request):
    period, error = validate_form(PeriodForm(request.GET))
    if error is not None:
        return error
    return JsonResponse({**period, "cells": selectors.order_activity(**period)})
