"""What a user may see right now, always read from the source of truth and never from an event."""
from django.db.models import Q

from accounts.models import RiderProfile, User
from orders.lifecycle import ACTIVE_DELIVERY_STATUSES, FINISHED_DELIVERY_STATUSES
from orders.models import Delivery
from tracking.location_store import latest_positions


def delivery_snapshot(customer, delivery_id):
    """Return the state of a delivery for its customer, or None if the delivery is not theirs."""
    delivery = Delivery.objects.filter(pk=delivery_id, order__customer=customer).first()
    if delivery is None:
        return None
    state = {"delivery_id": delivery.pk, "status": delivery.status}
    if delivery.status in FINISHED_DELIVERY_STATUSES:
        return {"type": "tracking.ended", **state}

    rider_id = delivery.assigned_rider_id
    position = latest_positions([rider_id]).get(rider_id) if rider_id is not None else None
    # Where the rider was before this delivery is none of the customer's business.
    if position is not None and position.recorded_at < delivery.assigned_at:
        position = None
    return {"type": "tracking.snapshot", **state, "rider_id": rider_id, "location": _location(position)}


def fleet_snapshot():
    """Return every rider who is online or carries a delivery, with their last known position."""
    deliveries = dict(
        Delivery.objects.filter(status__in=ACTIVE_DELIVERY_STATUSES).values_list("assigned_rider_id", "pk")
    )
    riders = RiderProfile.objects.filter(
        Q(is_online=True) | Q(pk__in=deliveries), user__is_active=True, user__role=User.Role.RIDER,
    ).order_by("pk").values("pk", "user__username", "is_online", "availability_status")
    positions = latest_positions(rider["pk"] for rider in riders)
    return {"type": "fleet.snapshot", "riders": [
        {
            "rider_id": rider["pk"],
            "username": rider["user__username"],
            "is_online": rider["is_online"],
            "availability_status": rider["availability_status"],
            "delivery_id": deliveries.get(rider["pk"]),
            "location": _location(positions.get(rider["pk"])),
        }
        for rider in riders
    ]}


def position_fields(position):
    """The sequence lets a browser ignore a position that is older than the one it already shows."""
    return {
        "latitude": position.latitude,
        "longitude": position.longitude,
        "sequence": position.sequence,
        "recorded_at": position.recorded_at.isoformat(),
    }


def _location(position):
    return None if position is None else {**position_fields(position), "is_stale": position.is_stale}
