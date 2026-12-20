from accounts.models import RiderProfile, User
from orders.delivery_actions import available_delivery_actions
from orders.lifecycle import ACTIVE_DELIVERY_STATUSES
from orders.models import Delivery

from .location_store import latest_positions


def active_riders():
    return (
        RiderProfile.objects.filter(user__role=User.Role.RIDER, user__is_active=True)
        .select_related("user").order_by("pk")
    )


def serialize_location(location):
    return {
        "latitude": format(location.latitude, ".6f"),
        "longitude": format(location.longitude, ".6f"),
        "recorded_at": location.recorded_at.isoformat(),
        "received_at": location.received_at.isoformat() if location.received_at else None,
        "accuracy_meters": location.accuracy_meters,
    }


def serialize_rider(rider):
    return serialize_riders([rider])[0]


def serialize_riders(riders):
    """Serialize several riders together, so that their positions and deliveries are read in one go."""
    positions = latest_positions(rider.pk for rider in riders)
    deliveries = {
        delivery.assigned_rider_id: {"id": delivery.pk, "order_id": delivery.order_id, "status": delivery.status}
        for delivery in Delivery.objects.filter(assigned_rider__in=riders, status__in=ACTIVE_DELIVERY_STATUSES)
    }
    return [_serialize_rider(rider, positions.get(rider.pk), deliveries.get(rider.pk)) for rider in riders]


def _serialize_rider(rider, position, delivery):
    return {
        "id": rider.pk,
        "user_id": rider.user_id,
        "name": rider.user.username,
        "vehicle_type": rider.vehicle_type,
        "is_online": rider.is_online,
        "availability_status": rider.availability_status,
        "last_seen_at": rider.last_seen_at,
        "created_at": rider.created_at,
        "updated_at": rider.updated_at,
        "latest_location": serialize_location(position) if position is not None else None,
        "current_delivery": delivery,
    }


def serialize_rider_delivery(delivery):
    order = delivery.order
    return {
        "id": delivery.pk,
        "order_id": delivery.order_id,
        "status": delivery.status,
        "pickup_address": order.pickup_address,
        "pickup_latitude": format(order.pickup_latitude, ".6f"),
        "pickup_longitude": format(order.pickup_longitude, ".6f"),
        "dropoff_address": order.dropoff_address,
        "dropoff_latitude": format(order.dropoff_latitude, ".6f"),
        "dropoff_longitude": format(order.dropoff_longitude, ".6f"),
        "delivery_instructions": order.delivery_instructions,
        "available_actions": available_delivery_actions(delivery.status),
        "created_at": delivery.created_at,
        "assigned_at": delivery.assigned_at,
        "picked_up_at": delivery.picked_up_at,
        "delivered_at": delivery.delivered_at,
        "cancelled_at": delivery.cancelled_at,
        "returned_at": delivery.returned_at,
    }


def serialize_delivery_history_event(event):
    return {
        "event_id": event.event_id,
        "previous_status": event.previous_status,
        "new_status": event.new_status,
        "source": event.source,
        "created_at": event.created_at,
    }
