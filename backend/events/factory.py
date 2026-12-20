from datetime import UTC
from uuid import uuid4

from django.utils import timezone

from .event_types import AggregateType, EventType
from .schemas import DomainEvent, EventValidationError, validate_payload

EVENT_SOURCE = "trackpulse"


def build_event(*, event_type, aggregate_type, aggregate_id, payload, occurred_at=None):
    """Validate one business fact and wrap it in the standard event envelope."""
    schema = validate_payload(event_type, payload)
    if aggregate_id in (None, ""):
        raise EventValidationError("aggregate_id is required because it becomes the Kafka message key.")
    if occurred_at is None:
        occurred_at = timezone.now()
    elif timezone.is_naive(occurred_at):
        raise EventValidationError("occurred_at must include a time zone.")

    return DomainEvent(
        event_id=uuid4(),
        event_type=EventType(event_type),
        event_version=schema.version,
        occurred_at=occurred_at.astimezone(UTC),
        source=EVENT_SOURCE,
        aggregate_type=AggregateType(aggregate_type),
        aggregate_id=str(aggregate_id),
        payload=dict(payload),
    )


def build_order_created_event(order):
    """Describe a saved order by IDs only. Addresses and instructions stay in PostgreSQL."""
    return build_event(
        event_type=EventType.ORDER_CREATED,
        aggregate_type=AggregateType.ORDER,
        aggregate_id=order.pk,
        payload={"order_id": order.pk, "customer_id": order.customer_id},
        occurred_at=order.created_at,
    )


def build_order_cancelled_event(order):
    """Describe a cancelled order. An open order has no such fact to report."""
    if order.delivery.cancelled_at is None:
        raise EventValidationError("Only a cancelled order can produce this event.")
    return build_event(
        event_type=EventType.ORDER_CANCELLED,
        aggregate_type=AggregateType.ORDER,
        aggregate_id=order.pk,
        payload={"order_id": order.pk, "customer_id": order.customer_id},
        occurred_at=order.delivery.cancelled_at,
    )