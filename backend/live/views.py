from django import forms
from django.conf import settings
from django.http import JsonResponse

from accounts.models import User
from accounts.permissions import require_auth, require_roles
from core.api import api_methods, error_response, form_data
from core.redis_client import RedisUnavailable

from .snapshots import delivery_snapshot
from .tickets import issue_ticket


@api_methods("POST")
@require_roles(User.Role.CUSTOMER)
def delivery_ticket(request, delivery_id):
    """Let a customer follow their own delivery. The WebSocket checks all of this again."""
    _, error = form_data(request, forms.Form, allow_empty=True)
    if error is not None:
        return error
    snapshot = delivery_snapshot(request.user, delivery_id)
    if snapshot is None:
        return error_response("resource_not_found", "Resource not found.", status=404)
    if snapshot["type"] == "tracking.ended":
        return error_response("tracking_ended", "This delivery is finished and can't be tracked any more.", status=409)
    return _ticket_response(request, f"/ws/tracking/{delivery_id}/")


@api_methods("POST")
@require_roles(User.Role.DISPATCHER, User.Role.ADMIN)
def fleet_ticket(request):
    _, error = form_data(request, forms.Form, allow_empty=True)
    if error is not None:
        return error
    return _ticket_response(request, "/ws/fleet/")


@api_methods("POST")
@require_auth
def updates_ticket(request):
    """For the connection that every signed-in page keeps open for notifications."""
    _, error = form_data(request, forms.Form, allow_empty=True)
    if error is not None:
        return error
    return _ticket_response(request, "/ws/updates/")


def _ticket_response(request, path):
    try:
        ticket = issue_ticket(request.auth_session, path)
    except RedisUnavailable:
        return error_response(
            "live_tracking_unavailable", "Live tracking is unavailable right now. Try again in a moment.", status=503,
        )
    return JsonResponse({
        "ticket": ticket,
        "websocket_path": path,
        "expires_in": settings.TRACKPULSE_LIVE_TICKET_SECONDS,
        # An open connection sends at least one message in this time, so a longer silence means it is dead.
        "refresh_seconds": settings.TRACKPULSE_LIVE_REFRESH_SECONDS,
    }, status=201)
