import json
import signal
from io import StringIO
from time import monotonic
from unittest.mock import Mock, patch

from confluent_kafka import KafkaError, KafkaException, TopicPartition
from django.conf import settings
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase

from events.consumer import EventConsumer, EventProcessingError
from events.consumer_groups import CONSUMER_GROUPS, ConsumerGroup
from events.event_types import AggregateType, EventType
from events.factory import build_event
from events.idempotency import Outcome
from events.management.commands import run_event_consumer
from events.producer import EventProducer
from events.schemas import EventValidationError, parse_event

QUIET = {"log_level": 0}


def order_event(order_id=101):
    return build_event(
        event_type=EventType.ORDER_CREATED,
        aggregate_type=AggregateType.ORDER,
        aggregate_id=order_id,
        payload={"order_id": order_id, "customer_id": 5},
    )


def as_message(value, *, error=None, offset=7, key=None):
    return Mock(**{
        "value.return_value": value, "key.return_value": key, "error.return_value": error,
        "topic.return_value": "order-events",
        "partition.return_value": 1, "offset.return_value": offset,
    })


def run_handler(group, event, **position):
    """Stands in for process_once(), so these tests need no database."""
    handler = group.handlers.get(event.event_type)
    if handler is None:
        return Outcome.SKIPPED
    handler(event)
    return Outcome.HANDLED


class ParseEventTests(SimpleTestCase):
    def test_message_becomes_the_same_event_again(self):
        event = order_event()
        self.assertEqual(parse_event(json.dumps(event.to_dict()).encode()), event)

    def test_invalid_messages_are_rejected(self):
        valid = order_event().to_dict()
        cases = {
            "no value": None,
            "not JSON": b"Order 101 has been created.",
            "not an object": b"[1, 2]",
            "missing field": json.dumps({key: value for key, value in valid.items() if key != "event_id"}),
            "unknown event type": json.dumps(valid | {"event_type": "order.eaten"}),
            "newer version": json.dumps(valid | {"event_version": 2}),
            "wrong payload": json.dumps(valid | {"payload": {"order_id": "101", "customer_id": 5}}),
            "payload is not an object": json.dumps(valid | {"payload": 101}),
        }
        for name, value in cases.items():
            with self.subTest(name), self.assertRaises(EventValidationError):
                parse_event(value)


@patch("events.consumer.process_once", run_handler)
class ProcessNextTests(SimpleTestCase):
    def setUp(self):
        self.calls = []
        self.client = Mock()
        self.client.commit.side_effect = lambda **options: self.calls.append("commit")
        patcher = patch("events.consumer.Consumer", return_value=self.client)
        self.consumer_class = patcher.start()
        self.addCleanup(patcher.stop)
        self.group = ConsumerGroup(
            "test-group", ("KAFKA_ORDER_TOPIC",), {EventType.ORDER_CREATED: lambda event: self.calls.append(event)},
        )
        self.consumer = EventConsumer(self.group, Mock(requested=False))

    def process(self, message):
        self.client.poll.return_value = message
        with self.assertLogs("events.consumer", "INFO") as logs:
            result = self.consumer.process_next()
        return result, logs.records[-1]

    def test_position_is_saved_by_hand_and_a_new_group_starts_at_the_beginning(self):
        config = self.consumer_class.call_args.args[0]
        self.assertEqual(
            (config["group.id"], config["enable.auto.commit"], config["auto.offset.reset"]),
            ("test-group", False, "earliest"),
        )
        self.assertEqual(self.client.subscribe.call_args.args[0], [settings.KAFKA_ORDER_TOPIC])

    def test_handler_runs_before_the_commit(self):
        event = order_event()
        message = as_message(json.dumps(event.to_dict()))
        handled, record = self.process(message)

        self.assertTrue(handled)
        self.assertEqual(self.calls, [event, "commit"])
        self.client.commit.assert_called_once_with(message=message, asynchronous=False)
        self.assertEqual((record.getMessage(), record.partition, record.offset), ("event_handled", 1, 7))

    def test_event_without_a_handler_is_skipped_and_committed(self):
        self.group.handlers.clear()
        _, record = self.process(as_message(json.dumps(order_event().to_dict())))
        self.assertEqual((record.getMessage(), self.calls), ("event_skipped", ["commit"]))

    def test_duplicate_is_committed_so_that_it_does_not_come_back(self):
        with patch("events.consumer.process_once", return_value=Outcome.DUPLICATE):
            _, record = self.process(as_message(json.dumps(order_event().to_dict())))
        self.assertEqual((record.getMessage(), self.calls), ("event_duplicate", ["commit"]))

    def test_failed_or_invalid_message_is_not_committed(self):
        def broken_handler(event):
            raise RuntimeError("customer@example.test is unreachable")

        self.group.handlers[EventType.ORDER_CREATED] = broken_handler
        for value, reason in (
            (json.dumps(order_event().to_dict()), "RuntimeError"), (b"broken", "not a valid event envelope"),
        ):
            with self.subTest(reason):
                with self.assertLogs("events.consumer", "ERROR") as logs, self.assertRaises(EventProcessingError) as raised:
                    self.client.poll.return_value = as_message(value)
                    self.consumer.process_next()
                self.assertIn("order-events partition 1 offset 7", str(raised.exception))
                self.assertIn(reason, str(raised.exception))
                self.assertNotIn("customer@example.test", str(raised.exception) + logs.records[0].error)
        self.assertEqual(self.calls, [])

    def test_no_message(self):
        self.client.poll.return_value = None
        self.assertFalse(self.consumer.process_next())

    def test_temporary_kafka_error_is_logged_and_a_fatal_one_stops_the_worker(self):
        handled, record = self.process(as_message(None, error=KafkaError(KafkaError._TRANSPORT)))
        self.assertEqual((handled, record.getMessage()), (False, "kafka_consumer_error"))

        self.client.poll.return_value = as_message(None, error=KafkaError(KafkaError._FATAL, "fenced", fatal=True))
        with self.assertRaises(KafkaException):
            self.consumer.process_next()
        self.assertEqual(self.calls, [])

    def test_failed_commit_does_not_stop_the_worker(self):
        self.client.commit.side_effect = KafkaException(KafkaError(KafkaError.ILLEGAL_GENERATION))
        self.client.poll.return_value = as_message(json.dumps(order_event().to_dict()))
        with self.assertLogs("events.consumer", "WARNING") as logs:
            self.assertTrue(self.consumer.process_next())
        self.assertEqual(logs.records[0].getMessage(), "offset_commit_failed")


@patch("events.consumer.process_once", run_handler)
class ConsumerGroupTests(SimpleTestCase):
    """Uses the Kafka library's in-process mock cluster, so no real broker is needed."""

    def setUp(self):
        self.producer = EventProducer({"test.mock.num.brokers": 3, **QUIET})
        self.consumers = []
        logs = self.assertLogs("events", "INFO")
        self.logs = logs.__enter__()
        self.addCleanup(logs.__exit__, None, None, None)
        # Runs first: the mock cluster lives inside the producer, so consumers must close before it goes.
        self.addCleanup(lambda: [consumer.close() for consumer in self.consumers])

    def publish(self, *order_ids):
        for order_id in order_ids:
            event = order_event(order_id)
            self.producer.publish(topic="order-events", key=event.aggregate_id, value=json.dumps(event.to_dict()))

    def join(self, group_id, handler):
        brokers = self.producer._producer.list_topics(timeout=5).brokers.values()
        consumer = EventConsumer(
            ConsumerGroup(group_id, ("KAFKA_ORDER_TOPIC",), {EventType.ORDER_CREATED: handler}), Mock(requested=False),
            {"bootstrap.servers": ",".join(f"{broker.host}:{broker.port}" for broker in brokers), **QUIET},
        )
        self.consumers.append(consumer)
        return consumer

    def run_until(self, done, *consumers):
        deadline = monotonic() + 20
        while not done() and monotonic() < deadline:
            for consumer in consumers:
                consumer.process_next(0.05)
        self.assertTrue(done(), "Timed out waiting for the consumers.")

    def test_members_share_the_partitions_while_another_group_gets_everything(self):
        orders = list(range(1, 13))
        self.publish(*orders)
        first, second, other_group = [], [], []
        members = (
            self.join("shared", lambda event: first.append(event.payload["order_id"])),
            self.join("shared", lambda event: second.append(event.payload["order_id"])),
            self.join("independent", lambda event: other_group.append(event.payload["order_id"])),
        )
        self.run_until(lambda: len(first + second) >= 12 and len(other_group) >= 12, *members)

        self.assertEqual(sorted(first + second), orders)
        self.assertTrue(first and second)
        self.assertEqual(sorted(other_group), orders)
        assigned = [
            record.partitions for record in self.logs.records
            if record.getMessage() == "partitions_assigned" and record.consumer_group == "shared" and record.partitions
        ]
        self.assertEqual(sorted(sum(assigned[-2:], [])), [f"order-events[{number}]" for number in range(4)])

    def test_saved_position_stays_at_the_message_that_failed(self):
        for _ in range(3):
            self.publish(101)
        seen = []

        def fail_on_second(event):
            seen.append(event.event_id)
            if len(seen) == 2:
                raise RuntimeError

        consumer = self.join("failing", fail_on_second)
        with self.assertRaises(EventProcessingError):
            self.run_until(lambda: False, consumer)

        failed = next(record for record in self.logs.records if record.getMessage() == "event_processing_failed")
        saved = consumer._consumer.committed([TopicPartition("order-events", failed.partition)], timeout=5)[0]
        self.assertEqual((failed.offset, saved.offset), (1, 1))


class ConsumerCommandTests(SimpleTestCase):
    def run_command(self, consumer, group="trackpulse-debug-v1"):
        output = StringIO()
        with patch.object(run_event_consumer, "EventConsumer", return_value=consumer):
            call_command("run_event_consumer", "--group", group, stdout=output)
        return output.getvalue()

    def test_ctrl_c_stops_after_the_current_event_and_leaves_the_group(self):
        consumer = Mock()
        consumer.process_next.side_effect = iter_then_interrupt(2)
        handler_before = signal.getsignal(signal.SIGINT)

        self.assertIn("Consumer stopped.", self.run_command(consumer))
        self.assertEqual(consumer.process_next.call_count, 3)
        consumer.close.assert_called_once_with()
        self.assertEqual(signal.getsignal(signal.SIGINT), handler_before)

    def test_failed_event_stops_the_command_with_its_position(self):
        consumer = Mock()
        consumer.process_next.side_effect = EventProcessingError("order-events partition 1 offset 7 (RuntimeError)")
        with self.assertRaisesMessage(CommandError, "Stopped at order-events partition 1 offset 7"):
            self.run_command(consumer)
        consumer.close.assert_called_once_with()

    def test_database_connection_stays_open_while_messages_arrive(self):
        consumer = Mock(**{"process_next.side_effect": [True, True, False, True, EventProcessingError("the end")]})
        with patch.object(run_event_consumer, "close_old_connections") as release:
            with self.assertRaises(CommandError):
                self.run_command(consumer)
        # Once when there was nothing to do, and once at the end.
        self.assertEqual(release.call_count, 2)

    def test_configured_groups_follow_the_plan(self):
        order, dispatch, delivery, location = (
            settings.KAFKA_ORDER_TOPIC, settings.KAFKA_DISPATCH_TOPIC,
            settings.KAFKA_DELIVERY_TOPIC, settings.KAFKA_LOCATION_TOPIC,
        )
        plan = {
            "trackpulse-notifications-v1": ([order, dispatch, delivery], "notifications-dlq", {
                "order.created", "assignment.offered", "dispatch.escalated",
                "delivery.assigned", "delivery.picked_up", "delivery.delivered",
            }),
            "trackpulse-analytics-v1": ([order, delivery], "analytics-dlq", {
                "order.created", "order.cancelled", "delivery.assigned", "delivery.delivered",
            }),
            "trackpulse-tracking-v1": ([order, delivery, location], "tracking-dlq", {
                "order.created", "order.cancelled", "delivery.assigned", "delivery.picked_up", "delivery.delivered",
                "rider.location.updated",
            }),
            "trackpulse-debug-v1": ([order], None, {"order.created", "order.cancelled"}),
        }
        self.assertEqual(plan, {
            group_id: (group.topics, group.dlq_topic, {str(event_type) for event_type in group.handlers})
            for group_id, group in CONSUMER_GROUPS.items()
        })


def iter_then_interrupt(events):
    """Pretend to handle some events, then press Ctrl+C while handling the next one."""
    calls = iter(range(events + 1))

    def process_next():
        if next(calls) == events:
            signal.raise_signal(signal.SIGINT)
        return True

    return process_next
