from datetime import datetime

from django.conf import settings

from events.idempotency import Outcome
from orders.lifecycle import DeliveryStatus

from .location_store import mark_persisted, save_if_newer
from .models import DeliveryTracking
from .positions import RiderPosition
from .services import persist_position

NO_LOCATION = {"latitude": None, "longitude": None, "location_recorded_at": None}


def track_order_created(event):
    _apply_status(event, DeliveryStatus.PLACED)


def track_order_cancelled(event):
    _apply_status(event, DeliveryStatus.CANCELLED)


def track_rider_assigned(event):
    # The position of an earlier rider must not be shown for the new one.
    _apply_status(event, DeliveryStatus.ASSIGNED, rider_id=event.payload["rider_id"], **NO_LOCATION)


def track_picked_up(event):
    _apply_status(event, DeliveryStatus.PICKED_UP, rider_id=event.payload["rider_id"])


def track_delivered(event):
    _apply_status(event, DeliveryStatus.DELIVERED, rider_id=event.payload["rider_id"])


def track_rider_location(event):
    """Keep the newest position in Redis, and store only one sample per interval in PostgreSQL."""
    payload = event.payload
    position = RiderPosition(
        rider_id=payload["rider_id"], latitude=payload["latitude"], longitude=payload["longitude"],
        recorded_at=event.occurred_at, received_at=datetime.fromisoformat(payload["received_at"]),
        accuracy_meters=payload["accuracy_meters"],
    )
    previous, persisted = save_if_newer(position)
    if position.sequence < previous:
        return Outcome.STALE
    # A repeated reading is checked too: the worker may have stopped right before it stored the sample.
    if position.sequence - persisted >= settings.TRACKPULSE_LOCATION_HISTORY_SECONDS * 1_000_000:
        persist_position(position)
        mark_persisted(position)
    return Outcome.DUPLICATE if position.sequence == previous else Outcome.HANDLED


def _apply_status(event, status, **changes):
    """Save a status unless a newer one is already there.

    Orders and deliveries use different topics, and Kafka keeps no order between topics.
    The time of the business event decides, not the time at which it arrived.
    """
    changes = {"status": status, "status_changed_at": event.occurred_at, **changes}
    tracking, created = DeliveryTracking.objects.get_or_create(order_id=event.payload["order_id"], defaults=changes)
    if not created:
        DeliveryTracking.objects.filter(pk=tracking.pk, status_changed_at__lt=event.occurred_at).update(**changes)
