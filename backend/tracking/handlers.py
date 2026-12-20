from django.db.models import Q

from orders.lifecycle import DeliveryStatus

from .models import DeliveryTracking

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
    """Move the rider's open order on the map, unless a newer position is already there."""
    DeliveryTracking.objects.filter(
        Q(location_recorded_at__isnull=True) | Q(location_recorded_at__lt=event.occurred_at),
        rider_id=event.payload["rider_id"], status__in=(DeliveryStatus.ASSIGNED, DeliveryStatus.PICKED_UP),
    ).update(
        latitude=event.payload["latitude"], longitude=event.payload["longitude"],
        location_recorded_at=event.occurred_at,
    )


def _apply_status(event, status, **changes):
    """Save a status unless a newer one is already there.

    Orders and deliveries use different topics, and Kafka keeps no order between topics.
    The time of the business event decides, not the time at which it arrived.
    """
    changes = {"status": status, "status_changed_at": event.occurred_at, **changes}
    tracking, created = DeliveryTracking.objects.get_or_create(order_id=event.payload["order_id"], defaults=changes)
    if not created:
        DeliveryTracking.objects.filter(pk=tracking.pk, status_changed_at__lt=event.occurred_at).update(**changes)
