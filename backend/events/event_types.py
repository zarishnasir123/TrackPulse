from django.db import models


class EventType(models.TextChoices):
    """Business facts that have already happened, so every name is in the past tense."""

    ORDER_CREATED = "order.created", "Order created"
    ORDER_CANCELLED = "order.cancelled", "Order cancelled"
    ASSIGNMENT_OFFERED = "assignment.offered", "Assignment offered"
    DISPATCH_ESCALATED = "dispatch.escalated", "Dispatch escalated"
    DELIVERY_ASSIGNED = "delivery.assigned", "Delivery assigned"
    DELIVERY_PICKED_UP = "delivery.picked_up", "Delivery picked up"
    DELIVERY_DELIVERED = "delivery.delivered", "Delivery delivered"
    RIDER_LOCATION_UPDATED = "rider.location.updated", "Rider location updated"


# Readings that arrive every few seconds and are soon replaced by the next one. They skip the outbox
# and get no ProcessedEvent row, so their handlers must cope with repeated and late events themselves.
TELEMETRY_EVENTS = frozenset({EventType.RIDER_LOCATION_UPDATED})


class AggregateType(models.TextChoices):
    """The business entity an event is about. Its ID becomes the Kafka message key."""

    ORDER = "order", "Order"
    DELIVERY = "delivery", "Delivery"
    RIDER = "rider", "Rider"
