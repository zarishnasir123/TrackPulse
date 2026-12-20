from functools import partial

from django.db import transaction

from accounts.models import RiderProfile, User
from events.event_types import EventType
from live.broadcast import broadcast_notifications, broadcast_operations_change

from .models import Notification
from .selectors import serialize_notification


def notify_order_created(event):
    _notify([event.payload["customer_id"]], event, "Order confirmed", "Your order #{order_id} has been placed.")


def notify_rider_offer(event):
    rider = RiderProfile.objects.get(pk=event.payload["rider_id"])
    _notify([rider.user_id], event, "New delivery offer", "Order #{order_id} is waiting for your answer.")


def notify_rider_assigned(event):
    _notify(
        [event.payload["customer_id"]], event,
        "Rider assigned", "A rider has been assigned to your order #{order_id}.",
    )


def notify_picked_up(event):
    _notify([event.payload["customer_id"]], event, "Order on the way", "Your order #{order_id} has been picked up.")


def notify_delivered(event):
    _notify([event.payload["customer_id"]], event, "Order delivered", "Your order #{order_id} has been delivered.")


def notify_dispatch_escalated(event):
    dispatchers = User.objects.filter(role=User.Role.DISPATCHER, is_active=True).values_list("pk", flat=True)
    _notify(dispatchers, event, "Dispatch needs attention", "No rider was found automatically for order #{order_id}.")


def _notify(recipient_ids, event, title, message):
    order_id = event.payload["order_id"]
    Notification.objects.bulk_create(
        Notification(
            recipient_id=recipient_id, order_id=order_id, event_id=event.event_id, event_type=event.event_type,
            title=title, message=message.format(order_id=order_id), occurred_at=event.occurred_at,
        )
        for recipient_id in recipient_ids
    )
    transaction.on_commit(partial(_push, event), robust=True)


def _push(event):
    """Show the saved notifications on the pages that are open right now. The others find them later."""
    saved = Notification.objects.filter(event_id=event.event_id).select_related("order__delivery")
    broadcast_notifications([(item.recipient_id, serialize_notification(item)) for item in saved])
    if event.event_type in (EventType.ASSIGNMENT_OFFERED, EventType.DISPATCH_ESCALATED):
        broadcast_operations_change("dispatch", event.payload["order_id"])
