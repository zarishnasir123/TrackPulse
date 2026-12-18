from django.db import transaction
from django.utils import timezone

from dispatch.services import cancel_delivery_dispatch, enqueue_delivery

from .models import Delivery, DeliveryStatusHistory, Order
from .selectors import orders_with_delivery


class OrderNotCancellable(Exception):
    pass


@transaction.atomic
def create_order(customer, data):
    order = Order.objects.create(customer=customer, **data)
    delivery = Delivery.objects.create(order=order, status=Delivery.Status.PLACED)
    DeliveryStatusHistory.objects.create(delivery=delivery, new_status=delivery.status, actor=customer)
    enqueue_delivery(delivery, now=delivery.created_at)
    return order


def get_customer_orders(customer, *, status=None):
    orders = orders_with_delivery().filter(customer=customer)
    if status:
        return orders.filter(delivery__status=status)
    return orders


def get_order_details(customer, order_id):
    return (
        get_customer_orders(customer)
        .prefetch_related("delivery__status_history")
        .get(pk=order_id)
    )


@transaction.atomic
def cancel_order(customer, order_id):
    order = Order.objects.get(pk=order_id, customer=customer)
    delivery = Delivery.objects.select_for_update().get(order=order)

    if (
        delivery.status != Delivery.Status.PLACED
        or delivery.assigned_rider_id is not None
        or delivery.assigned_at is not None
    ):
        raise OrderNotCancellable

    previous_status = delivery.status
    delivery.status = Delivery.Status.CANCELLED
    delivery.cancelled_at = timezone.now()
    delivery.save(update_fields=("status", "cancelled_at"))
    cancel_delivery_dispatch(delivery)
    DeliveryStatusHistory.objects.create(
        delivery=delivery,
        previous_status=previous_status,
        new_status=delivery.status,
        actor=customer,
    )
    return order
