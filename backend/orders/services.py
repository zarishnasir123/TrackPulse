from django.db import transaction

from dispatch.services import enqueue_delivery
from events.factory import build_order_created_event
from events.services import save_to_outbox

from .delivery_exceptions import DeliveryConflict, cancel_customer_delivery
from .delivery_transitions import append_delivery_history
from .models import Delivery, DeliveryStatusHistory, Order
from .selectors import orders_with_delivery


class OrderNotCancellable(Exception):
    pass


@transaction.atomic
def create_order(customer, data):
    order = Order.objects.create(customer=customer, **data)
    delivery = Delivery.objects.create(order=order, status=Delivery.Status.PLACED)
    append_delivery_history(
        delivery, None, source=DeliveryStatusHistory.Source.CUSTOMER, actor=customer,
        occurred_at=delivery.created_at,
    )
    enqueue_delivery(delivery, now=delivery.created_at)
    save_to_outbox(build_order_created_event(order))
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
    try:
        order.delivery = cancel_customer_delivery(order.delivery.pk, actor=customer, allow_replay=False)
    except DeliveryConflict as exc:
        raise OrderNotCancellable from exc
    return order
