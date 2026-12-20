from dataclasses import dataclass, field

from django.conf import settings

from .event_types import EventType
from .handlers import log_order_cancelled, log_order_created


@dataclass(frozen=True)
class ConsumerGroup:
    """One responsibility: the topics it reads and the function it runs for each event type.

    Kafka saves the reading position per group, so every group receives every event,
    while consumers inside one group share the partitions between them.
    """

    group_id: str
    topic_settings: tuple[str, ...]
    handlers: dict = field(default_factory=dict)

    @property
    def topics(self):
        return [getattr(settings, name) for name in self.topic_settings]


CONSUMER_GROUPS = {
    group.group_id: group
    for group in (
        # For trying things out. Its position never affects the business groups below.
        ConsumerGroup(
            "trackpulse-debug-v1",
            ("KAFKA_ORDER_TOPIC",),
            {EventType.ORDER_CREATED: log_order_created, EventType.ORDER_CANCELLED: log_order_cancelled},
        ),
        # These cannot run until they have handlers, or they would mark real events as done.
        ConsumerGroup(
            "trackpulse-notifications-v1", ("KAFKA_ORDER_TOPIC", "KAFKA_DISPATCH_TOPIC", "KAFKA_DELIVERY_TOPIC"),
        ),
        ConsumerGroup("trackpulse-analytics-v1", ("KAFKA_ORDER_TOPIC", "KAFKA_DELIVERY_TOPIC")),
        ConsumerGroup(
            "trackpulse-tracking-v1", ("KAFKA_ORDER_TOPIC", "KAFKA_DELIVERY_TOPIC", "KAFKA_LOCATION_TOPIC"),
        ),
    )
}
