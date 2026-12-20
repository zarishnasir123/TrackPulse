from django.db.models import Count, Q

from .lifecycle import ACTIVE_DELIVERY_STATUSES, FINISHED_DELIVERY_STATUSES, DeliveryStatus, can_cancel_delivery
from .models import Delivery, Order

STATUS_GROUPS = {
    "active": (DeliveryStatus.PLACED, *ACTIVE_DELIVERY_STATUSES),
    "finished": FINISHED_DELIVERY_STATUSES,
}


def orders_with_delivery():
    return Order.objects.select_related("delivery__assigned_rider__user", "customer").filter(delivery__isnull=False)


def search_orders(orders, text):
    """Find orders by their number, their delivery number or a part of an address."""
    matches = Q(pickup_address__icontains=text) | Q(dropoff_address__icontains=text)
    number = text.removeprefix("#")
    if number.isdecimal() and len(number) < 19:
        matches |= Q(pk=int(number)) | Q(delivery__pk=int(number))
    return orders.filter(matches)


def count_orders(customer):
    """Count a customer's orders by status, and together as active and finished."""
    counts = dict(
        Delivery.objects.filter(order__customer=customer).order_by().values_list("status").annotate(Count("pk"))
    )
    return {
        "total": sum(counts.values()),
        **{group: sum(counts.get(status, 0) for status in statuses) for group, statuses in STATUS_GROUPS.items()},
        "by_status": {status: counts.get(status, 0) for status in DeliveryStatus.values},
    }


def deliveries_for_rider(user):
    return (
        Delivery.objects.filter(assigned_rider__user_id=user.pk)
        .select_related("order")
        .order_by("-assigned_at", "-id")
    )


def serialize_delivery(delivery):
    rider = delivery.assigned_rider
    return {
        "id": delivery.pk,
        "status": delivery.status,
        "created_at": delivery.created_at,
        "assigned_rider_id": delivery.assigned_rider_id,
        "assigned_rider": None if rider is None else {
            "id": rider.pk, "name": rider.user.username, "vehicle_type": rider.vehicle_type,
        },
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
        "customer_name": order.customer.username,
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
