from datetime import UTC
from uuid import NAMESPACE_URL, uuid4, uuid5

from django.utils import timezone

from .event_types import AggregateType, EventType
from .schemas import DomainEvent, EventValidationError, validate_payload

EVENT_SOURCE = "trackpulse"


def build_event(*, event_type, aggregate_type, aggregate_id, payload, occurred_at=None, event_id=None):
    """Validate one business fact and wrap it in the standard event envelope."""
    schema = validate_payload(event_type, payload)
    if aggregate_id in (None, ""):
        raise EventValidationError("aggregate_id is required because it becomes the Kafka message key.")
    if occurred_at is None:
        occurred_at = timezone.now()
    elif timezone.is_naive(occurred_at):
        raise EventValidationError("occurred_at must include a time zone.")

    return DomainEvent(
        event_id=event_id or uuid4(),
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


def build_assignment_offered_event(offer):
    """Tell the world that a rider was asked. Offers belong to one delivery, so that is the aggregate."""
    reservation = offer.reservation
    delivery = reservation.dispatch_job.delivery
    return build_event(
        event_type=EventType.ASSIGNMENT_OFFERED,
        aggregate_type=AggregateType.DELIVERY,
        aggregate_id=delivery.pk,
        payload={
            "offer_id": str(offer.pk), "delivery_id": delivery.pk, "order_id": delivery.order_id,
            "rider_id": reservation.rider_id,
        },
        occurred_at=offer.offered_at,
    )


def build_dispatch_escalated_event(job, *, reason):
    """Report that automatic dispatch gave up and a dispatcher has to act."""
    return build_event(
        event_type=EventType.DISPATCH_ESCALATED,
        aggregate_type=AggregateType.DELIVERY,
        aggregate_id=job.delivery_id,
        payload={
            "dispatch_job_id": job.pk, "delivery_id": job.delivery_id, "order_id": job.delivery.order_id,
            "reason": reason,
        },
    )


def build_delivery_assigned_event(delivery):
    return _build_delivery_event(EventType.DELIVERY_ASSIGNED, delivery, delivery.assigned_at)


def build_delivery_picked_up_event(delivery):
    return _build_delivery_event(EventType.DELIVERY_PICKED_UP, delivery, delivery.picked_up_at)


def build_delivery_delivered_event(delivery):
    return _build_delivery_event(EventType.DELIVERY_DELIVERED, delivery, delivery.delivered_at)


def _build_delivery_event(event_type, delivery, occurred_at):
    if occurred_at is None:
        raise EventValidationError(f"The delivery has not reached '{event_type}' yet.")
    return build_event(
        event_type=event_type,
        aggregate_type=AggregateType.DELIVERY,
        aggregate_id=delivery.pk,
        payload={
            "delivery_id": delivery.pk, "order_id": delivery.order_id,
            "customer_id": delivery.order.customer_id, "rider_id": delivery.assigned_rider_id,
        },
        occurred_at=occurred_at,
    )


def build_rider_location_updated_event(position):
    """Use the GPS reading's own time, so consumers can tell an old position from a new one."""
    return build_event(
        event_type=EventType.RIDER_LOCATION_UPDATED,
        aggregate_type=AggregateType.RIDER,
        aggregate_id=position.rider_id,
        payload={
            "rider_id": position.rider_id, "latitude": position.latitude, "longitude": position.longitude,
            "accuracy_meters": position.accuracy_meters, "received_at": position.received_at.isoformat(),
        },
        occurred_at=position.recorded_at,
        # The same reading always gets the same ID, also when the phone sends it once more.
        event_id=uuid5(NAMESPACE_URL, f"trackpulse:rider:{position.rider_id}:location:{position.sequence}"),
    )
