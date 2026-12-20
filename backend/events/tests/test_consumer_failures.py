import json
from datetime import timedelta
from unittest.mock import Mock, patch

from django.contrib.auth.models import Permission
from django.db import OperationalError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import AuditLog, User
from events.consumer import EventConsumer
from events.consumer_groups import CONSUMER_GROUPS, ConsumerGroup
from events.errors import DependencyUnavailable
from events.event_types import EventType
from events.failures import replay_failure
from events.idempotency import process_once
from events.models import ConsumerFailure, ProcessedEvent
from events.tests.test_consumer import as_message, order_event
from events.tests.test_publisher import FakeProducer

FAILURE_LIST = reverse("admin:events_consumerfailure_changelist")
GROUP_ID = "trackpulse-notifications-v1"


class FakeStop:
    """Skips the waiting time, or asks the worker to stop when it would wait for the nth time."""

    def __init__(self, stop_at_wait=None):
        self.requested = False
        self.waits = []
        self._stop_at_wait = stop_at_wait

    def wait(self, seconds):
        if seconds:
            self.waits.append(round(seconds))
            if len(self.waits) == self._stop_at_wait:
                self.requested = True
            else:
                ConsumerFailure.objects.update(next_retry_at=timezone.now() - timedelta(seconds=1))


class Handler:
    """Writes one visible row per applied event, after failing a number of times."""

    def __init__(self, failures=0, error=RuntimeError("customer@example.test is unreachable")):
        self.failures, self.error, self.calls = failures, error, 0

    def __call__(self, event):
        self.calls += 1
        AuditLog.objects.create(action="TEST_EFFECT", resource_type="order", resource_id=event.aggregate_id)
        if self.calls <= self.failures:
            raise self.error


class FailureTestCase(TestCase):
    def setUp(self):
        self.dead_letters = FakeProducer()
        for patcher in (
            patch("events.consumer.EventProducer", return_value=self.dead_letters),
            # A worker refreshes its connection, but here it would close the test's transaction.
            patch("events.consumer.close_old_connections"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        logs = self.assertLogs("events", "INFO")
        self.logs = logs.__enter__()
        self.addCleanup(logs.__exit__, None, None, None)

    def consume(self, handler, *messages, stop=None, commit=None):
        """Run a fresh consumer process over the messages and return the offsets it committed."""
        group = ConsumerGroup(
            GROUP_ID, ("KAFKA_ORDER_TOPIC",), {EventType.ORDER_CREATED: handler}, "KAFKA_NOTIFICATIONS_DLQ_TOPIC",
        )
        self.stop = stop or FakeStop()
        client = Mock(**{"poll.side_effect": messages, "commit.side_effect": commit})
        with patch("events.consumer.Consumer", return_value=client):
            consumer = EventConsumer(group, self.stop)
        for _ in messages:
            consumer.process_next()
        return [call.kwargs["message"].offset() for call in client.commit.call_args_list]

    def message(self, event, offset=7):
        return as_message(json.dumps(event.to_dict()).encode(), offset=offset, key=event.aggregate_id.encode())

    def logged(self, name):
        return [record for record in self.logs.records if record.getMessage() == name]

    def effects(self):
        return AuditLog.objects.filter(action="TEST_EFFECT").count()


class RetryTests(FailureTestCase):
    def test_third_failure_moves_the_message_to_the_dead_letter_topic(self):
        event, handler = order_event(), Handler(failures=99)
        self.assertEqual(self.consume(handler, self.message(event)), [7])

        self.assertEqual((handler.calls, self.stop.waits), (3, [5, 10]))
        self.assertEqual((self.effects(), ProcessedEvent.objects.count()), (0, 0))
        failure = ConsumerFailure.objects.get()
        self.assertEqual((failure.status, failure.attempt_count, failure.event_id), ("DEAD_LETTERED", 3, event.event_id))

        (topic, key, letter), = self.dead_letters.sent
        self.assertEqual((topic, key), ("notifications-dlq", "101"))
        self.assertIsNotNone(letter.pop("failed_at"))
        self.assertEqual(letter, {
            "failure_id": f"{GROUP_ID}/order-events/1/7", "event_id": str(event.event_id),
            "consumer_group": GROUP_ID, "original_topic": "order-events", "original_partition": 1,
            "original_offset": 7, "attempt_count": 3, "error": "RuntimeError", "original_event": event.to_dict(),
        })

    def test_temporary_failure_recovers_without_a_dead_letter(self):
        handler = Handler(failures=1)
        self.assertEqual(self.consume(handler, self.message(order_event())), [7])
        self.assertEqual((handler.calls, self.stop.waits, self.effects()), (2, [5], 1))
        self.assertEqual(ConsumerFailure.objects.get().status, "RECOVERED")
        self.assertEqual(self.dead_letters.sent, [])

    def test_attempts_are_remembered_across_a_restart(self):
        event, handler = order_event(), Handler(failures=99)
        self.assertEqual(self.consume(handler, self.message(event), stop=FakeStop(stop_at_wait=1)), [])
        self.assertEqual((handler.calls, ConsumerFailure.objects.get().attempt_count), (1, 1))

        self.assertEqual(self.consume(handler, self.message(event)), [7])
        self.assertEqual((handler.calls, len(self.dead_letters.sent)), (3, 1))

    def test_invalid_message_goes_to_the_dead_letters_without_retries(self):
        handler = Handler()
        offsets = self.consume(handler, as_message(b"Order 101 \x00 created", offset=7, key=None))
        self.assertEqual((offsets, handler.calls, self.stop.waits), ([7], 0, []))
        letter = self.dead_letters.sent[0][2]
        self.assertEqual((letter["event_id"], letter["attempt_count"]), (None, 1))
        self.assertEqual(letter["error"], "The message is not a valid event envelope.")
        self.assertEqual(letter["original_event"], "Order 101  created")

    def test_next_message_continues_after_a_dead_letter(self):
        handler = Handler(failures=3)
        offsets = self.consume(handler, self.message(order_event(101), 7), self.message(order_event(102), 8))
        self.assertEqual((offsets, self.effects()), ([7, 8], 1))

    def test_personal_data_in_an_error_stays_in_the_database(self):
        self.consume(Handler(failures=99), self.message(order_event()))
        self.assertIn("customer@example.test", ConsumerFailure.objects.get().last_error)
        visible = json.dumps(self.dead_letters.sent) + " ".join(str(vars(record)) for record in self.logs.records)
        self.assertNotIn("customer@example.test", visible)


class OutageTests(FailureTestCase):
    def test_redis_outage_is_waited_out_and_never_counts_as_an_attempt(self):
        event, outage = order_event(), DependencyUnavailable("Redis is not reachable.")
        stopped = Handler(failures=99, error=outage)
        self.assertEqual(self.consume(stopped, self.message(event), stop=FakeStop(stop_at_wait=2)), [])

        handler = Handler(failures=5, error=outage)
        self.assertEqual(self.consume(handler, self.message(event)), [7])
        self.assertEqual((handler.calls, self.stop.waits, self.effects()), (6, [5] * 5, 1))
        self.assertEqual(len(self.logged("consumer_dependency_unavailable")), 7)
        self.assertEqual((ConsumerFailure.objects.count(), self.dead_letters.sent), (0, []))

    def test_offset_waits_until_the_dead_letter_is_confirmed(self):
        handler, event = Handler(failures=99), order_event()
        self.dead_letters.broken_keys = {"101"}
        self.assertEqual(self.consume(handler, self.message(event), stop=FakeStop(stop_at_wait=4)), [])
        self.assertEqual((handler.calls, self.stop.waits), (3, [5, 10, 5, 5]))
        self.assertEqual(ConsumerFailure.objects.get().status, "RETRYING")
        self.assertEqual(len(self.logged("dead_letter_publish_failed")), 2)

        self.dead_letters.broken_keys.clear()
        self.assertEqual(self.consume(handler, self.message(event)), [7])
        self.assertEqual((handler.calls, ConsumerFailure.objects.get().status), (3, "DEAD_LETTERED"))

    def test_crash_before_the_offset_commit_does_not_repeat_the_work(self):
        handler, event = Handler(failures=99), order_event()
        with self.assertRaises(SystemExit):
            self.consume(handler, self.message(event), commit=SystemExit)
        self.assertEqual(self.consume(handler, self.message(event)), [7])
        self.assertEqual((handler.calls, len(self.dead_letters.sent)), (3, 1))

    def test_crash_right_after_publishing_repeats_the_dead_letter_with_the_same_identity(self):
        handler, event = Handler(failures=99), order_event()
        original = ConsumerFailure.objects.filter
        with patch("events.consumer.send_to_dead_letters", side_effect=self.publish_then_crash):
            with self.assertRaises(SystemExit):
                self.consume(handler, self.message(event))
        self.assertEqual(original(status="RETRYING", attempt_count=3).count(), 1)

        self.assertEqual(self.consume(handler, self.message(event)), [7])
        self.assertEqual(handler.calls, 3)
        identities = [letter["failure_id"] for _, _, letter in self.dead_letters.sent]
        self.assertEqual(identities, [f"{GROUP_ID}/order-events/1/7"] * 2)

    def publish_then_crash(self, group, failure, producer):
        producer.publish(topic=group.dlq_topic, key=failure.message_key, value=json.dumps({"failure_id": failure.failure_id}))
        raise SystemExit

    def test_database_outage_does_not_use_up_attempts(self):
        handler = Handler()
        with patch("events.consumer.find_failure", side_effect=[OperationalError, OperationalError, None]):
            self.assertEqual(self.consume(handler, self.message(order_event())), [7])
        self.assertEqual((handler.calls, self.stop.waits, self.effects()), (1, [5, 5], 1))
        self.assertFalse(ConsumerFailure.objects.exists())


class ReplayTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(username="dlq_admin", email="dlq-admin@example.test")
        cls.event = order_event()
        cls.failure = cls.dead_letter(json.dumps(cls.event.to_dict()), 7, event_id=cls.event.event_id)

    @staticmethod
    def dead_letter(message, offset, **fields):
        return ConsumerFailure.objects.create(
            consumer_group=GROUP_ID, topic="order-events", partition=1, offset=offset, message=message,
            status="DEAD_LETTERED", attempt_count=3, last_error="RuntimeError: broken", **fields,
        )

    def setUp(self):
        self.handler = Handler()
        patcher = patch.dict(CONSUMER_GROUPS[GROUP_ID].handlers, {EventType.ORDER_CREATED: self.handler})
        patcher.start()
        self.addCleanup(patcher.stop)

    def replay(self, reason, *failures):
        return self.client.post(FAILURE_LIST, {
            "action": "replay", "reason": reason, "_selected_action": [failure.pk for failure in failures],
        }, follow=True)

    def effects(self):
        return AuditLog.objects.filter(action="TEST_EFFECT").count()

    def test_admin_replays_one_event_for_the_group_that_failed(self):
        self.client.force_login(self.admin)
        with self.assertLogs("events.failures", "INFO"):
            response = self.replay("Template fixed", self.failure)
        self.assertContains(response, "1 event(s) replayed.")

        self.failure.refresh_from_db()
        self.assertEqual(
            (self.failure.status, self.failure.replayed_by, self.failure.replay_reason),
            ("REPLAYED", self.admin, "Template fixed"),
        )
        self.assertEqual(self.effects(), 1)
        self.assertEqual(
            list(ProcessedEvent.objects.values_list("consumer_group", "event_id")), [(GROUP_ID, self.event.event_id)],
        )

    def test_event_that_was_handled_in_the_meantime_is_not_applied_again(self):
        process_once(CONSUMER_GROUPS[GROUP_ID], self.event, topic="order-events", partition=1, offset=9)
        with self.assertLogs("events.failures", "INFO"):
            replay_failure(self.failure.pk, actor=self.admin, reason="Just in case")
        self.assertEqual(self.effects(), 1)

    def test_failed_replay_changes_nothing_and_does_not_stop_the_others(self):
        broken = self.dead_letter("Order 102 has been created.", 8)
        self.client.force_login(self.admin)
        with self.assertLogs("events.failures", "INFO"):
            response = self.replay("Second try", broken, self.failure)
        self.assertContains(response, "not a valid event envelope")
        self.assertContains(response, "1 event(s) replayed.")
        broken.refresh_from_db()
        self.assertEqual((broken.status, broken.replayed_by), ("DEAD_LETTERED", None))

        self.handler.failures = 99
        other = order_event(103)
        failing = self.dead_letter(json.dumps(other.to_dict()), 9, event_id=other.event_id)
        self.assertContains(self.replay("Third try", failing), "0 event(s) replayed.")
        self.assertEqual((self.effects(), ProcessedEvent.objects.count()), (1, 1))

    def test_replay_needs_a_reason_and_the_provisioning_admin(self):
        self.client.force_login(self.admin)
        self.assertContains(self.replay(" ", self.failure), "Enter a reason first.")

        dispatcher = User.objects.create_user(
            username="dlq_dispatcher", email="dlq-dispatcher@example.test",
            role=User.Role.DISPATCHER, is_staff=True,
        )
        dispatcher.user_permissions.set(Permission.objects.filter(content_type__app_label="events"))
        self.client.force_login(dispatcher)
        self.assertEqual(self.replay("Let me in", self.failure).status_code, 403)
        self.failure.refresh_from_db()
        self.assertEqual((self.failure.status, self.effects()), ("DEAD_LETTERED", 0))
