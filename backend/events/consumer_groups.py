from dataclasses import dataclass, field

from django.conf import settings

from analytics import handlers as analytics
from notifications import handlers as notifications
from tracking import handlers as tracking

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
    # A group without a dead letter topic stops at the first message it cannot handle.
    dlq_setting: str = ""

    @property
    def topics(self):
        return [getattr(settings, name) for name in self.topic_settings]

    @property
    def dlq_topic(self):
        return getattr(settings, self.dlq_setting) if self.dlq_setting else None


CONSUMER_GROUPS = {
    group.group_id: group
    for group in (
        ConsumerGroup(
            "trackpulse-notifications-v1",
            ("KAFKA_ORDER_TOPIC", "KAFKA_DISPATCH_TOPIC", "KAFKA_DELIVERY_TOPIC"),
            {
                EventType.ORDER_CREATED: notifications.notify_order_created,
                EventType.ASSIGNMENT_OFFERED: notifications.notify_rider_offer,
                EventType.DISPATCH_ESCALATED: notifications.notify_dispatch_escalated,
                EventType.DELIVERY_ASSIGNED: notifications.notify_rider_assigned,
                EventType.DELIVERY_PICKED_UP: notifications.notify_picked_up,
                EventType.DELIVERY_DELIVERED: notifications.notify_delivered,
            },
            "KAFKA_NOTIFICATIONS_DLQ_TOPIC",
        ),
        ConsumerGroup(
            "trackpulse-analytics-v1",
            ("KAFKA_ORDER_TOPIC", "KAFKA_DELIVERY_TOPIC"),
            {
                EventType.ORDER_CREATED: analytics.count_order,
                EventType.ORDER_CANCELLED: analytics.count_cancelled_order,
                EventType.DELIVERY_ASSIGNED: analytics.count_assignment,
                EventType.DELIVERY_DELIVERED: analytics.count_completed_delivery,
            },
            "KAFKA_ANALYTICS_DLQ_TOPIC",
        ),
        ConsumerGroup(
            "trackpulse-tracking-v1",
            ("KAFKA_ORDER_TOPIC", "KAFKA_DELIVERY_TOPIC", "KAFKA_LOCATION_TOPIC"),
            {
                EventType.ORDER_CREATED: tracking.track_order_created,
                EventType.ORDER_CANCELLED: tracking.track_order_cancelled,
                EventType.DELIVERY_ASSIGNED: tracking.track_rider_assigned,
                EventType.DELIVERY_PICKED_UP: tracking.track_picked_up,
                EventType.DELIVERY_DELIVERED: tracking.track_delivered,
                EventType.RIDER_LOCATION_UPDATED: tracking.track_rider_location,
            },
            "KAFKA_TRACKING_DLQ_TOPIC",
        ),
        # For trying things out. Its position never affects the business groups above.
        ConsumerGroup(
            "trackpulse-debug-v1",
            ("KAFKA_ORDER_TOPIC",),
            {EventType.ORDER_CREATED: log_order_created, EventType.ORDER_CANCELLED: log_order_cancelled},
        ),
    )
}
