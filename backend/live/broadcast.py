"""Sends live updates from the Kafka worker to the web server, which holds the browser connections.

The two are separate processes. Redis carries the messages between them as a channel layer. It keeps
no history, so a missed message is gone. That is fine, because every connection regularly gets a
fresh snapshot.
"""
import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from redis import RedisError

from orders.lifecycle import ACTIVE_DELIVERY_STATUSES
from orders.models import Delivery

from .snapshots import position_fields

logger = logging.getLogger(__name__)

FLEET_GROUP = "fleet.dispatchers"
OPERATIONS_GROUP = "operations.dispatchers"


def delivery_group(delivery_id):
    return f"delivery.{delivery_id}"


def user_group(user_id):
    return f"user.{user_id}"


def broadcast_position(position):
    """Send a rider's new position to the dispatchers, and to the customer whose order they carry."""
    if position.is_stale:
        # A worker that was down has to catch up first. Nobody needs to see where a rider was back then.
        return
    # PostgreSQL is asked every time. Once a delivery is completed, its customer must not see the
    # rider any more, even if the event about the completion has not arrived yet.
    delivery = Delivery.objects.filter(
        assigned_rider_id=position.rider_id, status__in=ACTIVE_DELIVERY_STATUSES,
        assigned_at__lte=position.recorded_at,
    ).only("pk", "status").first()
    groups = [FLEET_GROUP]
    if delivery is not None:
        groups.append(delivery_group(delivery.pk))
    _send(groups, {"type": "location.update", "update": {
        "type": "location.update",
        "delivery_id": delivery.pk if delivery is not None else None,
        "status": delivery.status if delivery is not None else None,
        "rider_id": position.rider_id,
        **position_fields(position),
    }})


def broadcast_delivery_change(order_id):
    """Ask the connections of a delivery to read its state again."""
    delivery_id = Delivery.objects.filter(order_id=order_id).values_list("pk", flat=True).first()
    if delivery_id is not None:
        _send([delivery_group(delivery_id)], {"type": "state.changed"})


def broadcast_notifications(notifications):
    """Send each saved notification to the open pages of its recipient."""
    for recipient_id, notification in notifications:
        _send([user_group(recipient_id)], {"type": "notification.created", "update": {
            "type": "notification.created", "notification": notification,
        }})


def broadcast_unread_change(user_id):
    """Let the user's other tabs and devices count the unread notifications again."""
    _send([user_group(user_id)], {"type": "state.changed"})


def broadcast_operations_change(topic, order_id=None):
    """Tell the dispatchers' pages that some of their numbers are out of date.

    Only the hint travels this way. The pages then ask the API, so nothing depends on this message.
    """
    _send([OPERATIONS_GROUP], {"type": "operations.changed", "update": {
        "type": "operations.changed", "topic": topic, "order_id": order_id,
    }})


def _send(groups, message):
    async def send_to_all():
        layer = get_channel_layer()
        for group in groups:
            await layer.group_send(group, message)

    try:
        async_to_sync(send_to_all)()
    except (RedisError, OSError) as exc:
        logger.warning("live_broadcast_failed", extra={"error": type(exc).__name__})
