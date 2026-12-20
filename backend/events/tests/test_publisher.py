import json
import signal
from io import StringIO
from unittest.mock import Mock, patch

from confluent_kafka import Consumer, TopicPartition
from django.core.management import CommandError, call_command
from django.db import OperationalError, connection, transaction
from django.test import SimpleTestCase, TestCase, TransactionTestCase

from accounts.models import User
from events.event_types import AggregateType, EventType
from events.factory import build_event
from events.management.commands import run_outbox_publisher
from events.models import OutboxEvent
from events.producer import EventProducer, PublishError
from events.publisher import publish_next_event
from events.services import save_to_outbox
from orders.services import create_order
from orders.tests.test_orders import ORDER_DATA

QUIET = {"log_level": 0}


def save_order_event(order_id):
    with transaction.atomic():
        return save_to_outbox(build_event(
            event_type=EventType.ORDER_CREATED,
            aggregate_type=AggregateType.ORDER,
            aggregate_id=order_id,
            payload={"order_id": order_id, "customer_id": 5},
        ))


class FakeProducer:
    """Confirms every message unless it is told to fail a number of times first."""

    def __init__(self, failures=0):
        self.failures = failures
        self.sent = []

    def publish(self, *, topic, key, value):
        self.sent.append((topic, key, json.loads(value)))
        if self.failures:
            self.failures -= 1
            raise PublishError("Local: Message timed out")
        return Mock(partition=lambda: 1, offset=lambda: len(self.sent) - 1)


class PublishNextEventTests(TestCase):
    def test_oldest_event_goes_first_with_its_stored_topic_key_and_message(self):
        first, second = save_order_event(101), save_order_event(102)
        producer = FakeProducer()

        with self.assertLogs("events.publisher", "INFO") as logs:
            self.assertEqual(publish_next_event(producer), first)
        self.assertEqual(producer.sent, [("order-events", "101", first.payload)])
        self.assertEqual((logs.records[0].partition, logs.records[0].offset), (1, 0))

        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.status, first.attempt_count), ("PUBLISHED", 1))
        self.assertIsNotNone(first.published_at)
        self.assertEqual((second.status, second.attempt_count), ("PENDING", 0))

    def test_nothing_waiting(self):
        self.assertIsNone(publish_next_event(FakeProducer()))

    def test_unconfirmed_event_stays_pending_and_is_retried_before_newer_events(self):
        event = save_order_event(101)
        save_order_event(102)
        producer = FakeProducer(failures=1)

        with self.assertLogs("events.publisher", "WARNING"), self.assertRaises(PublishError):
            publish_next_event(producer)
        event.refresh_from_db()
        self.assertEqual((event.status, event.attempt_count, event.published_at), ("PENDING", 1, None))
        self.assertEqual(event.last_error, "Local: Message timed out")

        with self.assertLogs("events.publisher", "INFO"):
            publish_next_event(producer)
        event.refresh_from_db()
        self.assertEqual((event.status, event.attempt_count, event.last_error), ("PUBLISHED", 2, ""))
        self.assertEqual([key for _, key, _ in producer.sent], ["101", "101"])

    def test_crash_before_the_status_update_sends_the_same_event_id_again(self):
        event = save_order_event(101)
        producer = FakeProducer()

        with patch("events.publisher._record_attempt", side_effect=OperationalError("connection lost")):
            with self.assertRaises(OperationalError):
                publish_next_event(producer)
        event.refresh_from_db()
        self.assertEqual(event.status, "PENDING")

        with self.assertLogs("events.publisher", "INFO"):
            publish_next_event(producer)
        self.assertEqual([message["event_id"] for _, _, message in producer.sent], [str(event.event_id)] * 2)


class PublisherTransactionTests(TransactionTestCase):
    def test_no_transaction_is_open_while_kafka_answers(self):
        save_order_event(101)
        producer = FakeProducer()
        in_transaction = []
        original = producer.publish
        producer.publish = lambda **message: (in_transaction.append(connection.in_atomic_block), original(**message))[1]

        with self.assertLogs("events.publisher", "INFO"):
            publish_next_event(producer)
        self.assertEqual(in_transaction, [False])


class KafkaClientTests(TestCase):
    """Uses the Kafka library's in-process mock cluster, so no real broker is needed."""

    def test_new_order_reaches_kafka_as_its_saved_message(self):
        customer = User.objects.create_user(username="kafka_customer", email="kafka-customer@example.test")
        order = create_order(customer, ORDER_DATA)
        producer = EventProducer({"test.mock.num.brokers": 3, **QUIET})

        with self.assertLogs("events.publisher", "INFO") as logs:
            event = publish_next_event(producer)

        message = self.read_message(producer, logs.records[0])
        self.assertEqual(message.key().decode(), str(order.pk))
        self.assertEqual(json.loads(message.value()), event.payload)

    def read_message(self, producer, record):
        """Fetch the message from the exact partition and offset that the publisher logged."""
        brokers = producer._producer.list_topics(timeout=5).brokers.values()
        consumer = Consumer({
            "bootstrap.servers": ",".join(f"{broker.host}:{broker.port}" for broker in brokers),
            "group.id": "test", "enable.auto.commit": False, **QUIET,
        })
        try:
            consumer.assign([TopicPartition(record.topic, record.partition, record.offset)])
            message = consumer.poll(15)
        finally:
            # The mock cluster lives inside the producer, so close the consumer while it still exists.
            consumer.close()
        self.assertIsNotNone(message)
        self.assertIsNone(message.error())
        return message


class UnreachableKafkaTests(SimpleTestCase):
    def test_timeout_is_reported_as_a_failure(self):
        producer = EventProducer({"bootstrap.servers": "127.0.0.1:1", "message.timeout.ms": 300, **QUIET})
        with self.assertRaisesMessage(PublishError, "Message timed out"):
            producer.publish(topic="order-events", key="101", value="{}")

    def test_message_refused_by_the_client_is_reported_as_a_failure(self):
        producer = EventProducer({"bootstrap.servers": "127.0.0.1:1", **QUIET})
        with self.assertRaisesMessage(PublishError, "too large"):
            producer.publish(topic="order-events", key="101", value="x" * 2_000_000)


class PublisherCommandTests(TestCase):
    def run_command(self, producer, *args):
        output = StringIO()
        with patch.object(run_outbox_publisher, "EventProducer", return_value=producer):
            call_command("run_outbox_publisher", *args, stdout=output)
        return output.getvalue()

    def test_once_publishes_everything_that_is_waiting(self):
        save_order_event(101)
        save_order_event(102)
        with self.assertLogs("events.publisher", "INFO"):
            self.assertIn("Published 2 events.", self.run_command(FakeProducer(), "--once"))
        self.assertFalse(OutboxEvent.objects.filter(status="PENDING").exists())

    def test_once_reports_a_kafka_failure(self):
        save_order_event(101)
        with self.assertLogs("events.publisher", "WARNING"), self.assertRaisesMessage(CommandError, "Kafka failed"):
            self.run_command(FakeProducer(failures=1), "--once")
        self.assertTrue(OutboxEvent.objects.filter(status="PENDING").exists())

    def test_worker_retries_after_a_failure_and_stops_cleanly_on_ctrl_c(self):
        save_order_event(101)
        save_order_event(102)
        waits = []

        def pause(command, seconds):
            waits.append(seconds)
            if seconds == run_outbox_publisher.POLL_SECONDS:
                # Nothing is left to publish, so press Ctrl+C the way the terminal would.
                signal.raise_signal(signal.SIGINT)

        handler_before = signal.getsignal(signal.SIGINT)
        with (
            patch.object(run_outbox_publisher.Command, "pause", pause),
            patch.object(run_outbox_publisher, "close_old_connections"),
            self.assertLogs("events.publisher", "INFO"),
        ):
            output = self.run_command(FakeProducer(failures=1))

        self.assertEqual(waits, [run_outbox_publisher.RETRY_SECONDS, 0, 0, run_outbox_publisher.POLL_SECONDS])
        self.assertIn("Outbox publisher stopped.", output)
        self.assertFalse(OutboxEvent.objects.filter(status="PENDING").exists())
        self.assertEqual(signal.getsignal(signal.SIGINT), handler_before)
