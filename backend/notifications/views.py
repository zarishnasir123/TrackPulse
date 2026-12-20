from django import forms
from django.http import JsonResponse
from django.utils import timezone

from accounts.permissions import require_auth
from core.api import api_methods, error_response, form_data, paginate, validate_form
from live.broadcast import broadcast_unread_change

from .models import Notification
from .selectors import CATEGORIES, notifications_for, serialize_notification, unread_count


class NotificationFilters(forms.Form):
    unread = forms.TypedChoiceField(
        choices=(("true", "Unread"), ("false", "Read")), coerce=lambda value: value == "true",
        empty_value=None, required=False,
    )
    category = forms.ChoiceField(choices=list(CATEGORIES.items()), required=False)


class MarkAllReadForm(forms.Form):
    """The newest notification the user has seen. Anything that arrived later stays unread."""

    up_to_id = forms.IntegerField(min_value=1, max_value=2**63 - 1, required=False)


@api_methods("GET")
@require_auth
def list_notifications(request):
    filters, error = validate_form(NotificationFilters(request.GET))
    if error is not None:
        return error
    return paginate(request, notifications_for(request.user, **filters), serialize_notification)


@api_methods("GET")
@require_auth
def count_unread(request):
    return JsonResponse({"unread_count": unread_count(request.user)})


@api_methods("POST")
@require_auth
def mark_read(request, notification_id):
    _, error = form_data(request, forms.Form, allow_empty=True)
    if error is not None:
        return error
    notification = notifications_for(request.user).filter(pk=notification_id).first()
    if notification is None:
        return error_response("resource_not_found", "Resource not found.", status=404)
    if notification.read_at is None:
        notification.read_at = timezone.now()
        notification.save(update_fields=("read_at",))
        broadcast_unread_change(request.user.pk)
    return JsonResponse({
        "notification": serialize_notification(notification), "unread_count": unread_count(request.user),
    })


@api_methods("POST")
@require_auth
def mark_all_read(request):
    data, error = form_data(request, MarkAllReadForm, allow_empty=True)
    if error is not None:
        return error
    unread = Notification.objects.filter(recipient=request.user, read_at__isnull=True)
    if data["up_to_id"] is not None:
        unread = unread.filter(pk__lte=data["up_to_id"])
    if unread.update(read_at=timezone.now()):
        broadcast_unread_change(request.user.pk)
    return JsonResponse({"unread_count": unread_count(request.user)})
