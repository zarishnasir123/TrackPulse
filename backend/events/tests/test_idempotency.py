import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import Mock, patch

from confluent_kafka import KafkaError, KafkaException
from django.db import connection
from django.test import TestCase, TransactionTestCase

from accounts.models import AuditLog
from events.consumer import EventConsumer, EventProcessingError
from events.consumer_groups import ConsumerGroup
from events.event_types import EventType
from events.idempotency import Outcome, process_once
from events.models import ProcessedEvent
from events.tests.test_consumer import as_message, order_event

POSITION = {"topic": "order-events", "partition": 1, "offset": 7}


def save_effect(event):
    """A handler with a visible business result: one row per applied event."""
    AuditLog.objects.create(action="TEST_EFFECT", resource_type="order", resource_id=event.aggregate_id)


def group(group_id="notifications", handler=save_effect):
    return ConsumerGroup(group_id, ("KAFKA_ORDER_TOPIC",), {EventType.ORDER_CREATED: handler})


class ProcessOnceTests(TestCase):
    def test_repeated_event_changes_the_business_data_once(self):
        event = order_event()
        self.assertEqual(process_once(group(), event, **POSITION), Outcome.HANDLED)
        self.assertEqual(process_once(group(), event, **POSITION | {"offset": 9}), Outcome.DUPLICATE)

        self.assertEqual(AuditLog.objects.count(), 1)
        processed = ProcessedEvent.objects.get()
        self.assertEqual((processed.consumer_group, processed.event_id), ("notifications", event.event_id))
        self.assertEqual((processed.topic, processed.partition, processed.offset), ("order-events", 1, 7))

    def test_every_group_applies_the_event_itself(self):
        event = order_event()
        for group_id in ("notifications", "analytics", "tracking"):
            self.assertEqual(process_once(group(group_id), event, **POSITION), Outcome.HANDLED)
        self.assertEqual(AuditLog.objects.count(), 3)

    def test_failed_handler_leaves_no_trace_and_can_be_tried_again(self):
        event = order_event()

        def fail_halfway(event):
            save_effect(event)
            raise RuntimeError("notification service unavailable")

        with self.assertRaises(RuntimeError):
            process_once(group(handler=fail_halfway), event, **POSITION)
        self.assertEqual((AuditLog.objects.count(), ProcessedEvent.objects.count()), (0, 0))

        self.assertEqual(process_once(group(), event, **POSITION), Outcome.HANDLED)
        self.assertEqual(AuditLog.objects.count(), 1)

    def test_event_without_a_handler_is_not_marked_as_processed(self):
        unrelated = ConsumerGroup("notifications", ("KAFKA_ORDER_TOPIC",), {EventType.ORDER_CANCELLED: save_effect})
        self.assertEqual(process_once(unrelated, order_event(), **POSITION), Outcome.SKIPPED)
        self.assertFalse(ProcessedEvent.objects.exists())


class ConcurrentProcessingTests(TransactionTestCase):
    def test_two_workers_with_the_same_event_apply_it_once(self):
        event, barrier = order_event(), Barrier(2)

        def work(offset):
            try:
                barrier.wait()
                return process_once(group(), event, **POSITION | {"offset": offset})
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as workers:
            outcomes = list(workers.map(work, (7, 9)))
        self.assertEqual(sorted(outcomes), [Outcome.DUPLICATE, Outcome.HANDLED])
        self.assertEqual(AuditLog.objects.count(), 1)


class ConsumerRestartTests(TestCase):
    """Follows the offsets that a real consumer would commit and continue from."""

    def setUp(self):
        logs = self.assertLogs("events.consumer", "INFO")
        self.logs = logs.__enter__()
        self.addCleanup(logs.__exit__, None, None, None)

    def consume(self, *messages, commit=None):
        client = Mock(**{"poll.side_effect": messages, "commit.side_effect": commit})
        with patch("events.consumer.Consumer", return_value=client):
            consumer = EventConsumer(group(), Mock(requested=False))
        for _ in messages:
            consumer.process_next()
        return [call.kwargs["message"].offset() for call in client.commit.call_args_list]

    def outcomes(self):
        return [record.getMessage() for record in self.logs.records]

    def test_event_published_twice_is_applied_once_and_every_offset_is_committed(self):
        aaa, bbb = order_event(101), order_event(104)
        committed = self.consume(*(
            as_message(json.dumps(event.to_dict()), offset=offset) for offset, event in enumerate((aaa, bbb, aaa))
        ))
        self.assertEqual(self.outcomes(), ["event_handled", "event_handled", "event_duplicate"])
        self.assertEqual(committed, [0, 1, 2])
        self.assertEqual(sorted(AuditLog.objects.values_list("resource_id", flat=True)), ["101", "104"])

    def test_crash_between_the_database_and_the_offset_commit(self):
        message = as_message(json.dumps(order_event().to_dict()), offset=0)
        with self.assertRaises(SystemExit):
            self.consume(message, commit=SystemExit)
        self.assertEqual(AuditLog.objects.count(), 1)

        self.assertEqual(self.consume(message), [0])
        self.assertEqual(self.outcomes()[-1], "event_duplicate")
        self.assertEqual(AuditLog.objects.count(), 1)

    def test_refused_commit_does_not_lose_or_repeat_work(self):
        message = as_message(json.dumps(order_event().to_dict()), offset=0)
        self.consume(message, commit=KafkaException(KafkaError(KafkaError.ILLEGAL_GENERATION)))
        self.consume(message)
        self.assertEqual(self.outcomes(), ["offset_commit_failed", "event_handled", "event_duplicate"])
        self.assertEqual(AuditLog.objects.count(), 1)

    def test_failed_event_is_not_committed_and_is_applied_after_a_restart(self):
        message = as_message(json.dumps(order_event().to_dict()), offset=0)
        with patch("events.tests.test_idempotency.AuditLog.objects.create", side_effect=RuntimeError):
            with self.assertRaises(EventProcessingError):
                self.consume(message)
        self.assertFalse(ProcessedEvent.objects.exists())

        self.assertEqual(self.consume(message), [0])
        self.assertEqual(AuditLog.objects.count(), 1)
