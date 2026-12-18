from accounts.models import RiderProfile, User
from orders.delivery_actions import available_delivery_actions


def riders_with_latest_location():
    return RiderProfile.objects.filter(
        user__role=User.Role.RIDER,
        user__is_active=True,
    ).select_related("latest_location").order_by("pk")


def serialize_location(location):
    return {
        "latitude": format(location.latitude, ".6f"),
        "longitude": format(location.longitude, ".6f"),
        "recorded_at": location.recorded_at.isoformat(),
        "received_at": location.received_at.isoformat() if location.received_at else None,
        "accuracy_meters": location.accuracy_meters,
    }


def serialize_rider(rider):
    latest = getattr(rider, "latest_location", None)
    return {
        "id": rider.pk,
        "user_id": rider.user_id,
        "vehicle_type": rider.vehicle_type,
        "is_online": rider.is_online,
        "availability_status": rider.availability_status,
        "last_seen_at": rider.last_seen_at,
        "created_at": rider.created_at,
        "updated_at": rider.updated_at,
        "latest_location": serialize_location(latest) if latest is not None else None,
    }


def serialize_rider_delivery(delivery):
    order = delivery.order
    return {
        "id": delivery.pk,
        "order_id": delivery.order_id,
        "status": delivery.status,
        "pickup_address": order.pickup_address,
        "dropoff_address": order.dropoff_address,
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
