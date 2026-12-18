from .lifecycle import can_cancel_delivery
from .models import Delivery, Order


def orders_with_delivery():
    return Order.objects.select_related("delivery").filter(delivery__isnull=False)


def deliveries_for_rider(user):
    return (
        Delivery.objects.filter(assigned_rider__user_id=user.pk)
        .select_related("order")
        .order_by("-assigned_at", "-id")
    )


def serialize_delivery(delivery):
    return {
        "id": delivery.pk,
        "status": delivery.status,
        "created_at": delivery.created_at,
        "assigned_rider_id": delivery.assigned_rider_id,
        "assigned_at": delivery.assigned_at,
        "picked_up_at": delivery.picked_up_at,
        "delivered_at": delivery.delivered_at,
        "cancelled_at": delivery.cancelled_at,
        "returned_at": delivery.returned_at,
        "can_cancel": can_cancel_delivery(
            delivery.status, picked_up_at=delivery.picked_up_at,
            assigned_rider_id=delivery.assigned_rider_id, assigned_at=delivery.assigned_at,
        ),
    }


def serialize_order(order, *, include_history=False):
    delivery = order.delivery
    delivery_data = serialize_delivery(delivery)
    if include_history:
        delivery_data["status_history"] = [
            {
                "previous_status": item.previous_status,
                "new_status": item.new_status,
                "actor_id": item.actor_id,
                "created_at": item.created_at,
            }
            for item in delivery.status_history.all()
        ]

    return {
        "id": order.pk,
        "customer_id": order.customer_id,
        "pickup_address": order.pickup_address,
        "pickup_latitude": format(order.pickup_latitude, ".6f"),
        "pickup_longitude": format(order.pickup_longitude, ".6f"),
        "dropoff_address": order.dropoff_address,
        "dropoff_latitude": format(order.dropoff_latitude, ".6f"),
        "dropoff_longitude": format(order.dropoff_longitude, ".6f"),
        "description": order.description,
        "delivery_instructions": order.delivery_instructions,
        "created_at": order.created_at,
        "updated_at": order.updated_at,
        "delivery": delivery_data,
    }
