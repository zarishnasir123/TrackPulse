"""Deliveries and GPS readings along the whole path: from the API through Kafka to the consumers."""
import json
import logging
from time import monotonic
from unittest.mock import Mock, patch

from django.test import TestCase, override_settings

from analytics.models import DailyAnalytics
from dispatch.worker_logging import DispatchLogFormatter
from events.consumer import EventConsumer
from events.consumer_groups import CONSUMER_GROUPS
from events.models import ConsumerFailure, OutboxEvent, ProcessedEvent
from events.producer import EventProducer
from events.publisher import publish_next_event
from events.tests.test_publisher import QUIET
from notifications.models import Notification
from orders.models import Delivery
from orders.tests.test_delivery_integration import (
    LIFECYCLE_SETTINGS, LOCATION_URL, ORDER_PAYLOAD, PICKUP, DeliveryScenario,
)
from tracking.location_store import latest_positions
from tracking.models import DeliveryTracking, RiderLocation

EXPECTED_WORK = {"trackpulse-notifications-v1": 5, "trackpulse-analytics-v1": 3, "trackpulse-tracking-v1": 4}


class LogRecorder(logging.Handler):
    """Keeps every line exactly as the workers print it."""

    def __init__(self):
        super().__init__(logging.INFO)
        self.setFormatter(DispatchLogFormatter())
        self.lines = []

    def emit(self, record):
        self.lines.append(self.format(record))


@override_settings(**LIFECYCLE_SETTINGS)
class KafkaEndToEndTests(DeliveryScenario, TestCase):
    """Uses the Kafka library's in-process mock cluster, so no real broker is needed."""

    def setUp(self):
        super().setUp()
        self.recorder = LogRecorder()
        for name in ("events", "dispatch", "orders.delivery_exceptions"):
            logger = logging.getLogger(name)
            handlers, logger.handlers = logger.handlers, [self.recorder]
            self.addCleanup(setattr, logger, "handlers", handlers)
        # A worker refreshes its connection, but here it would close the test's transaction.
        patcher = patch("events.consumer.close_old_connections")
        patcher.start()
        self.addCleanup(patcher.stop)

    def deliver(self):
        with self.captureOnCommitCallbacks(execute=True):
            delivery, _ = self.assigned_delivery()
            self.at_dropoff(delivery)
            self.otp = self.generate_code(delivery)["otp"]
            self.action(delivery, "complete", Delivery.Status.DELIVERED, data={"otp": self.otp})
        return delivery

    def consume(self, producer, group_ids, *, duplicates):
        """Run the consumers until they have recognised that many repeated events."""
        brokers = producer._producer.list_topics(timeout=5).brokers.values()
        servers = ",".join(f"{broker.host}:{broker.port}" for broker in brokers)
        consumers = [
            EventConsumer(CONSUMER_GROUPS[group_id], Mock(requested=False), {"bootstrap.servers": servers, **QUIET})
            for group_id in group_ids
        ]
        try:
            deadline = monotonic() + 25
            while self.count("event_duplicate") < duplicates and monotonic() < deadline:
                for consumer in consumers:
                    consumer.process_next(0.05)
        finally:
            for consumer in consumers:
                consumer.close()

    def logs(self, **wanted):
        lines = [json.loads(line) for line in self.recorder.lines]
        return [line for line in lines if all(line.get(name) == value for name, value in wanted.items())]

    def count(self, event):
        return len(self.logs(event=event))

    def test_delivery_reaches_every_consumer_exactly_once(self):
        delivery = self.deliver()
        producer = EventProducer({"test.mock.num.brokers": 3, **QUIET})
        while publish_next_event(producer):
            pass
        for event in OutboxEvent.objects.all():
            producer.publish(topic=event.topic, key=event.message_key, value=json.dumps(event.payload))
        # Every event is in Kafka twice, so half of the useful messages must end as duplicates.
        self.consume(producer, EXPECTED_WORK, duplicates=sum(EXPECTED_WORK.values()))

        self.assertEqual(OutboxEvent.objects.filter(status="PUBLISHED", attempt_count=1).count(), 5)
        for group_id, handled in EXPECTED_WORK.items():
            self.assertEqual(ProcessedEvent.objects.filter(consumer_group=group_id).count(), handled, group_id)
        self.assertFalse(ConsumerFailure.objects.exists())
        self.assertEqual(
            list(Notification.objects.filter(recipient=self.customer).order_by("occurred_at").values_list("title", flat=True)),
            ["Order confirmed", "Rider assigned", "Order on the way", "Order delivered"],
        )
        totals = DailyAnalytics.objects.get()
        self.assertEqual((totals.total_orders, totals.assigned_deliveries, totals.completed_deliveries), (1, 1, 1))
        self.assertEqual(DeliveryTracking.objects.get().status, "DELIVERED")

        with self.subTest("one event_id leads through all logs"):
            event = OutboxEvent.objects.get(event_type="delivery.delivered")
            steps = [line["event"] for line in self.logs(event_id=str(event.event_id))]
            self.assertEqual(steps[:3], ["outbox_event_saved", "outbox_event_claimed", "outbox_event_published"])
            self.assertEqual(sorted(steps[3:]), ["event_duplicate"] * 3 + ["event_handled"] * 3)
            self.assertTrue(all(isinstance(line["process"], int) for line in self.logs()))

        with self.subTest("logs hold no private data"):
            text = "\n".join(self.recorder.lines)
            for private in (
                ORDER_PAYLOAD["pickup_address"], ORDER_PAYLOAD["dropoff_address"], "@example.test", "Bearer",
                f'"{self.otp}"', *(token for _, token in self.sessions.values()),
            ):
                self.assertNotIn(private, text)
        self.assertEqual(delivery.order_id, DeliveryTracking.objects.get().order_id)

    def test_gps_reading_goes_straight_through_kafka_to_redis(self):
        producer = EventProducer({"test.mock.num.brokers": 3, **QUIET})
        reading = self.reading(PICKUP)
        with patch("events.telemetry._shared_producer", return_value=producer):
            # The phone sends the reading again, as it would after a lost answer.
            for _ in range(2):
                self.assertEqual(self.post("rider", LOCATION_URL, reading).status_code, 202)
        self.assertEqual(latest_positions([self.rider.pk]), {})
        self.consume(producer, ["trackpulse-tracking-v1"], duplicates=1)

        position = latest_positions([self.rider.pk])[self.rider.pk]
        self.assertEqual((position.point, position.accuracy_meters), (tuple(map(float, PICKUP)), 12))
        outcomes = [(line["event"], line["message_key"]) for line in self.logs(event_type="rider.location.updated")]
        self.assertEqual(outcomes, [("event_handled", str(self.rider.pk)), ("event_duplicate", str(self.rider.pk))])
        self.assertEqual(RiderLocation.objects.count(), 1)
        self.assertFalse(OutboxEvent.objects.exists() or ProcessedEvent.objects.exists())
