import json
import signal
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from threading import Barrier, Lock
from time import monotonic
from unittest.mock import Mock, patch
from uuid import uuid4

from confluent_kafka import Consumer, KafkaError, KafkaException, TopicPartition
from django.core.management import CommandError, call_command
from django.db import OperationalError, connection, transaction
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from accounts.models import User
from events.event_types import AggregateType, EventType
from events.factory import build_event
from events.management.commands import run_outbox_publisher
from events.models import OutboxEvent
from events.producer import EventProducer, PublishError
from events.publisher import claim_next_event, publish_next_event, retry_delay
from events.services import save_to_outbox
from orders.services import create_order
from orders.tests.test_orders import ORDER_DATA

QUIET = {"log_level": 0}
TIMED_OUT = "Local: Message timed out"


def save_event(order_id, event_type=EventType.ORDER_CREATED):
    with transaction.atomic():
        return save_to_outbox(build_event(
            event_type=event_type,
            aggregate_type=AggregateType.ORDER,
            aggregate_id=order_id,
            payload={"order_id": order_id, "customer_id": 5},
        ))


def make_due(**filters):
    """Move retries and leases into the past instead of waiting for them."""
    past = timezone.now() - timedelta(seconds=1)
    OutboxEvent.objects.filter(status="RETRY_SCHEDULED", **filters).update(next_retry_at=past)
    OutboxEvent.objects.filter(status="PROCESSING", **filters).update(lease_expires_at=past)


class FakeProducer:
    """Confirms every message, except those whose key is listed as broken."""

    def __init__(self, *broken_keys):
        self.broken_keys = set(broken_keys)
        self.sent = []

    def publish(self, *, topic, key, value):
        self.sent.append((topic, key, json.loads(value)))
        if key in self.broken_keys:
            raise PublishError(TIMED_OUT)
        return Mock(partition=lambda: 1, offset=lambda: len(self.sent) - 1)

    @property
    def keys(self):
        return [key for _, key, _ in self.sent]


class QuietLogsMixin:
    def setUp(self):
        super().setUp()
        logs = self.assertLogs("events", "INFO")
        self.logs = logs.__enter__()
        self.addCleanup(logs.__exit__, None, None, None)
        # assertLogs() fails when nothing was logged, which is fine for tests that check other things.
        run_outbox_publisher.logger.info("test started")

    def logged(self, message):
        return [record for record in self.logs.records if record.getMessage() == message]


class PublishingTests(QuietLogsMixin, TestCase):
    def test_oldest_event_goes_first_with_its_stored_topic_key_and_message(self):
        first, second = save_event(101), save_event(102)
        producer = FakeProducer()

        self.assertEqual(publish_next_event(producer), first)
        self.assertEqual(producer.sent, [("order-events", "101", first.payload)])

        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.status, first.attempt_count), ("PUBLISHED", 1))
        self.assertIsNotNone(first.published_at)
        self.assertEqual((first.claim_token, first.lease_expires_at), (None, None))
        self.assertEqual((second.status, second.attempt_count), ("PENDING", 0))
        record = self.logged("outbox_event_published")[0]
        self.assertEqual((record.partition, record.offset, record.attempt_count), (1, 0, 1))

    def test_nothing_waiting(self):
        self.assertIsNone(publish_next_event(FakeProducer()))

    @patch("events.publisher.random.uniform", return_value=1)
    def test_each_failure_doubles_the_wait_until_the_last_attempt_fails(self, _):
        event = save_event(101)
        producer = FakeProducer("101")

        for attempt, seconds in enumerate((5, 10, 20, 40), start=1):
            with self.subTest(attempt=attempt):
                before = timezone.now()
                publish_next_event(producer)
                event.refresh_from_db()
                self.assertEqual(
                    (event.status, event.attempt_count, event.last_error), ("RETRY_SCHEDULED", attempt, TIMED_OUT),
                )
                self.assertEqual((event.claim_token, event.lease_expires_at), (None, None))
                self.assertAlmostEqual((event.next_retry_at - before).total_seconds(), seconds, delta=1)
                self.assertIsNone(claim_next_event())
                make_due()

        publish_next_event(producer)
        event.refresh_from_db()
        self.assertEqual((event.status, event.attempt_count), ("FAILED", 5))
        self.assertEqual(len(self.logged("outbox_event_failed")), 1)
        self.assertEqual({message["event_id"] for _, _, message in producer.sent}, {str(event.event_id)})
        self.assertIsNone(claim_next_event())

    def test_retry_delay_is_capped_and_never_shorter_than_planned(self):
        with override_settings(KAFKA_PUBLISH_RETRY_SECONDS=5, KAFKA_PUBLISH_RETRY_MAX_SECONDS=60):
            for attempt, planned in ((1, 5), (4, 40), (5, 60), (50, 60)):
                with self.subTest(attempt=attempt):
                    delay = retry_delay(attempt).total_seconds()
                    self.assertTrue(planned <= delay <= planned * 1.2, delay)


class EventOrderTests(QuietLogsMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.created = save_event(101)
        self.cancelled = save_event(101, EventType.ORDER_CANCELLED)
        self.other_order = save_event(102)

    def test_later_event_of_an_order_waits_while_other_orders_continue(self):
        producer = FakeProducer("101")
        publish_next_event(producer)
        publish_next_event(producer)
        self.assertEqual(producer.keys, ["101", "102"])
        self.assertIsNone(publish_next_event(producer))

        producer.broken_keys.clear()
        make_due()
        publish_next_event(producer)
        publish_next_event(producer)
        types = [message["event_type"] for _, key, message in producer.sent if key == "101"]
        self.assertEqual(types, ["order.created", "order.created", "order.cancelled"])

    def test_later_event_also_waits_while_the_first_is_claimed_or_failed(self):
        self.assertEqual(claim_next_event(), self.created)
        self.assertEqual(claim_next_event(), self.other_order)
        self.assertIsNone(claim_next_event())

        OutboxEvent.objects.filter(pk=self.created.pk).update(
            status="FAILED", claim_token=None, lease_expires_at=None,
        )
        self.assertIsNone(claim_next_event())


class CrashRecoveryTests(QuietLogsMixin, TestCase):
    def test_another_worker_takes_over_after_the_lease_and_the_old_worker_is_ignored(self):
        event = save_event(101)
        worker_a = claim_next_event()
        self.assertIsNone(claim_next_event())

        make_due()
        worker_b = claim_next_event()
        self.assertEqual((worker_b.pk, worker_b.event_id), (event.pk, event.event_id))
        self.assertNotEqual(worker_a.claim_token, worker_b.claim_token)
        self.assertEqual(worker_b.attempt_count, 2)

        with patch("events.publisher.claim_next_event", return_value=worker_a):
            publish_next_event(FakeProducer())
            publish_next_event(FakeProducer("101"))
        self.assertEqual(len(self.logged("outbox_claim_lost")), 2)
        event.refresh_from_db()
        self.assertEqual((event.status, event.claim_token), ("PROCESSING", worker_b.claim_token))

        with patch("events.publisher.claim_next_event", return_value=worker_b):
            publish_next_event(FakeProducer())
        event.refresh_from_db()
        self.assertEqual(event.status, "PUBLISHED")

    def test_result_is_refused_after_the_lease_even_without_a_new_owner(self):
        event = save_event(101)
        claimed = claim_next_event()
        make_due()
        with patch("events.publisher.claim_next_event", return_value=claimed):
            publish_next_event(FakeProducer())
        event.refresh_from_db()
        self.assertEqual(event.status, "PROCESSING")

    def test_crash_after_kafka_confirmed_sends_the_same_event_id_again(self):
        event = save_event(101)
        producer = FakeProducer()
        with patch("events.publisher._save_result", side_effect=OperationalError("connection lost")):
            with self.assertRaises(OperationalError):
                publish_next_event(producer)

        make_due()
        publish_next_event(producer)
        event.refresh_from_db()
        self.assertEqual((event.status, event.attempt_count), ("PUBLISHED", 2))
        self.assertEqual([message["event_id"] for _, _, message in producer.sent], [str(event.event_id)] * 2)

    def test_crash_during_the_last_attempt_ends_as_failed(self):
        event = save_event(101)
        other = save_event(102)
        OutboxEvent.objects.filter(pk=event.pk).update(
            status="PROCESSING", attempt_count=5, claim_token=uuid4(), lease_expires_at=timezone.now(),
        )
        self.assertEqual(claim_next_event(), other)
        event.refresh_from_db()
        self.assertEqual((event.status, event.attempt_count, event.claim_token), ("FAILED", 5, None))
        self.assertIn("worker stopped", event.last_error)


class ConcurrentPublisherTests(QuietLogsMixin, TransactionTestCase):
    def run_in_threads(self, function, count):
        def call(number):
            try:
                return function(number)
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=count) as workers:
            return list(workers.map(call, range(count)))

    def test_row_locked_by_one_worker_is_skipped_by_the_other(self):
        first, second = save_event(101), save_event(102)
        with transaction.atomic():
            OutboxEvent.objects.select_for_update().get(pk=first.pk)
            started = monotonic()
            claimed = self.run_in_threads(lambda _: claim_next_event(), 1)
            self.assertLess(monotonic() - started, 5)
        self.assertEqual(claimed, [second])

    def test_many_workers_send_every_event_once_and_keep_each_order_in_sequence(self):
        for _ in range(4):
            for order_id in range(1, 9):
                save_event(order_id)
        expected = defaultdict(list)
        for event in OutboxEvent.objects.all():
            expected[event.message_key].append(str(event.event_id))

        sent, lock, barrier = defaultdict(list), Lock(), Barrier(4)

        class SharedProducer(FakeProducer):
            def publish(self, *, topic, key, value):
                with lock:
                    sent[key].append(json.loads(value)["event_id"])
                return super().publish(topic=topic, key=key, value=value)

        def work(_):
            producer, deadline = SharedProducer(), monotonic() + 30
            barrier.wait()
            while OutboxEvent.objects.exclude(status="PUBLISHED").exists() and monotonic() < deadline:
                publish_next_event(producer)
            return len(producer.sent)

        per_worker = self.run_in_threads(work, 4)
        self.assertEqual(sent, expected)
        self.assertEqual(sum(per_worker), 32)

    def test_no_transaction_is_open_while_kafka_answers(self):
        save_event(101)
        producer = FakeProducer()
        in_transaction = []
        original = producer.publish
        producer.publish = lambda **message: (in_transaction.append(connection.in_atomic_block), original(**message))[1]
        publish_next_event(producer)
        self.assertEqual(in_transaction, [False])


class KafkaClientTests(QuietLogsMixin, TestCase):
    """Uses the Kafka library's in-process mock cluster, so no real broker is needed."""

    def test_new_order_reaches_kafka_as_its_saved_message(self):
        customer = User.objects.create_user(username="kafka_customer", email="kafka-customer@example.test")
        order = create_order(customer, ORDER_DATA)
        producer = EventProducer({"test.mock.num.brokers": 3, **QUIET})

        event = publish_next_event(producer)

        message = self.read_message(producer, self.logged("outbox_event_published")[0])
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


class KafkaFailureTests(SimpleTestCase):
    def test_timeout_is_reported_as_a_failure(self):
        producer = EventProducer({"bootstrap.servers": "127.0.0.1:1", "message.timeout.ms": 300, **QUIET})
        with self.assertRaisesMessage(PublishError, "Message timed out"):
            producer.publish(topic="order-events", key="101", value="{}")

    def test_message_refused_by_the_client_is_reported_as_a_failure(self):
        producer = EventProducer({"bootstrap.servers": "127.0.0.1:1", **QUIET})
        with self.assertRaisesMessage(PublishError, "too large"):
            producer.publish(topic="order-events", key="101", value="x" * 2_000_000)

    def test_fatal_error_replaces_the_client(self):
        producer = EventProducer({"bootstrap.servers": "127.0.0.1:1", **QUIET})
        broken_client = producer._producer = Mock()
        broken_client.produce.side_effect = KafkaException(KafkaError(KafkaError._FATAL, "client disabled", fatal=True))
        with self.assertRaisesMessage(PublishError, "client disabled"):
            producer.publish(topic="order-events", key="101", value="{}")
        self.assertIsNot(producer._producer, broken_client)


class PublisherCommandTests(QuietLogsMixin, TestCase):
    def run_command(self, producer, *args):
        output = StringIO()
        with patch.object(run_outbox_publisher, "EventProducer", return_value=producer):
            call_command("run_outbox_publisher", *args, stdout=output)
        return output.getvalue()

    def test_once_publishes_everything_that_is_ready(self):
        save_event(101)
        save_event(102)
        self.assertIn("Published 2 events.", self.run_command(FakeProducer(), "--once"))
        self.assertFalse(OutboxEvent.objects.exclude(status="PUBLISHED").exists())

    def test_once_reports_events_that_kafka_did_not_confirm(self):
        save_event(101)
        save_event(102)
        with self.assertRaisesMessage(CommandError, "Published 1 events. Kafka did not confirm 1."):
            self.run_command(FakeProducer("101"), "--once")

    def test_worker_continues_with_other_events_and_stops_cleanly_on_ctrl_c(self):
        save_event(101)
        save_event(102)
        waits = []

        def pause(command, seconds):
            waits.append(seconds)
            if seconds == run_outbox_publisher.POLL_SECONDS:
                # Nothing is ready any more, so press Ctrl+C the way the terminal would.
                signal.raise_signal(signal.SIGINT)

        handler_before = signal.getsignal(signal.SIGINT)
        with (
            patch.object(run_outbox_publisher.Command, "pause", pause),
            patch.object(run_outbox_publisher, "close_old_connections"),
        ):
            output = self.run_command(FakeProducer("101"))

        self.assertEqual(waits, [0, 0, run_outbox_publisher.POLL_SECONDS])
        self.assertIn("Outbox publisher stopped.", output)
        statuses = list(OutboxEvent.objects.values_list("status", flat=True))
        self.assertEqual(statuses, ["RETRY_SCHEDULED", "PUBLISHED"])
        self.assertEqual(signal.getsignal(signal.SIGINT), handler_before)

    def test_worker_survives_a_lost_database_connection(self):
        command = run_outbox_publisher.Command()
        with patch.object(run_outbox_publisher, "publish_next_event", side_effect=OperationalError("gone")):
            self.assertEqual(command.publish_one(FakeProducer()), run_outbox_publisher.DATABASE_RETRY_SECONDS)
