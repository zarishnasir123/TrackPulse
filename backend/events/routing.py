from dataclasses import dataclass

from django.conf import settings

from .event_types import EventType

# Setting names instead of topic names, so each environment can use its own topics.
TOPIC_SETTINGS = {
    EventType.ORDER_CREATED: "KAFKA_ORDER_TOPIC",
    EventType.ORDER_CANCELLED: "KAFKA_ORDER_TOPIC",
    EventType.ASSIGNMENT_OFFERED: "KAFKA_DISPATCH_TOPIC",
    EventType.DISPATCH_ESCALATED: "KAFKA_DISPATCH_TOPIC",
    EventType.DELIVERY_ASSIGNED: "KAFKA_DELIVERY_TOPIC",
    EventType.DELIVERY_PICKED_UP: "KAFKA_DELIVERY_TOPIC",
    EventType.DELIVERY_DELIVERED: "KAFKA_DELIVERY_TOPIC",
    EventType.RIDER_LOCATION_UPDATED: "KAFKA_LOCATION_TOPIC",
}


@dataclass(frozen=True)
class EventRoute:
    topic: str
    key: str


def route_event(event):
    """Pick the topic by event type and the message key by aggregate.

    The same key always goes to the same partition, so events about one order
    (or one delivery, or one rider) keep their order within that topic.
    """
    return EventRoute(topic=getattr(settings, TOPIC_SETTINGS[event.event_type]), key=event.aggregate_id)
