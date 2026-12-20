from datetime import datetime
from unittest.mock import patch
from uuid import uuid4

from django.db import DatabaseError, IntegrityError, transaction
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from accounts.models import User
from dispatch.models import DispatchJob
from events.event_types import AggregateType, EventType
from events.factory import build_event
from events.models import OutboxEvent
from events.services import save_to_outbox
from orders.delivery_exceptions import cancel_customer_delivery
from orders.models import Delivery, DeliveryStatusHistory, Order
from orders.services import OrderNotCancellable, cancel_order, create_order
from orders.tests.test_orders import ORDER_DATA


def order_created_event():
    return build_event(
        event_type=EventType.ORDER_CREATED,
        aggregate_type=AggregateType.ORDER,
        aggregate_id=101,
        payload={"order_id": 101, "customer_id": 5},
    )


class OrderCreationOutboxTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(username="outbox_customer", email="outbox-customer@example.test")

    def assert_nothing_was_saved(self):
        for model in (Order, Delivery, DeliveryStatusHistory, DispatchJob, OutboxEvent):
            with self.subTest(model=model.__name__):
                self.assertFalse(model.objects.exists())

    def test_order_dispatch_job_and_event_are_saved_together(self):
        order = create_order(self.customer, ORDER_DATA)

        job = DispatchJob.objects.get(delivery__order=order)
        self.assertEqual(job.status, DispatchJob.Status.PENDING)

        event = OutboxEvent.objects.get()
        self.assertEqual(
            (event.event_type, event.event_version, event.aggregate_type, event.aggregate_id),
            ("order.created", 1, "order", str(order.pk)),
        )
        self.assertEqual((event.topic, event.message_key), ("order-events", str(order.pk)))
        self.assertEqual(event.payload["event_id"], str(event.event_id))
        self.assertEqual(event.payload["payload"], {"order_id": order.pk, "customer_id": self.customer.pk})

        self.assertEqual((event.status, event.attempt_count, event.published_at), ("PENDING", 0, None))
        self.assertLessEqual(event.next_retry_at, timezone.now())

    def test_failed_event_save_rolls_back_the_order(self):
        with patch.object(OutboxEvent.objects, "create", side_effect=DatabaseError("outbox unavailable")):
            with self.assertRaisesMessage(DatabaseError, "outbox unavailable"):
                create_order(self.customer, ORDER_DATA)
        self.assert_nothing_was_saved()

    def test_crash_before_commit_also_discards_the_saved_event(self):
        with self.assertRaisesMessage(RuntimeError, "server crash"), transaction.atomic():
            create_order(self.customer, ORDER_DATA)
            self.assertEqual(OutboxEvent.objects.count(), 1)
            raise RuntimeError("server crash")
        self.assert_nothing_was_saved()


class OrderCancellationOutboxTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(username="cancel_customer", email="cancel-customer@example.test")

    def setUp(self):
        self.order = create_order(self.customer, ORDER_DATA)

    def cancelled_events(self):
        return OutboxEvent.objects.filter(event_type=EventType.ORDER_CANCELLED)

    def test_both_cancel_paths_save_an_event_after_the_created_one(self):
        paths = {
            "orders API": lambda order: cancel_order(self.customer, order.pk),
            "delivery API": lambda order: cancel_customer_delivery(order.delivery.pk, actor=self.customer),
        }
        for name, cancel in paths.items():
            with self.subTest(path=name):
                order = create_order(self.customer, ORDER_DATA)
                cancel(order)

                events = OutboxEvent.objects.filter(message_key=str(order.pk))
                self.assertEqual([event.event_type for event in events], ["order.created", "order.cancelled"])
                cancelled = events[1]
                self.assertEqual((cancelled.topic, cancelled.status), ("order-events", "PENDING"))
                delivery = Delivery.objects.get(order=order)
                self.assertEqual(datetime.fromisoformat(cancelled.payload["occurred_at"]), delivery.cancelled_at)

    def test_repeated_or_refused_cancel_saves_no_second_event(self):
        cancel_customer_delivery(self.order.delivery.pk, actor=self.customer)
        cancel_customer_delivery(self.order.delivery.pk, actor=self.customer)
        with self.assertRaises(OrderNotCancellable):
            cancel_order(self.customer, self.order.pk)
        self.assertEqual(self.cancelled_events().count(), 1)

    def test_failed_event_save_keeps_the_order_active(self):
        with patch.object(OutboxEvent.objects, "create", side_effect=DatabaseError("outbox unavailable")):
            with self.assertRaisesMessage(DatabaseError, "outbox unavailable"):
                cancel_order(self.customer, self.order.pk)

        delivery = Delivery.objects.get(order=self.order)
        self.assertEqual(delivery.status, Delivery.Status.PLACED)
        self.assertEqual(delivery.dispatch_jobs.get().status, DispatchJob.Status.PENDING)
        self.assertFalse(self.cancelled_events().exists())


class OutboxRuleTests(TestCase):
    def test_same_event_cannot_be_stored_twice(self):
        event = order_created_event()
        save_to_outbox(event)
        with self.assertRaises(IntegrityError), transaction.atomic():
            save_to_outbox(event)
        self.assertEqual(OutboxEvent.objects.count(), 1)

    def test_database_rejects_inconsistent_publishing_state(self):
        save_to_outbox(order_created_event())
        for constraint, changes in (
            ("outbox_event_status_valid", {"status": "SENT"}),
            ("outbox_event_published_matches", {"status": "PUBLISHED"}),
            ("outbox_event_published_matches", {"published_at": timezone.now()}),
            ("outbox_event_claim_matches", {"status": "PROCESSING"}),
            ("outbox_event_claim_matches", {"claim_token": uuid4()}),
            ("outbox_event_claim_matches", {"lease_expires_at": timezone.now()}),
        ):
            with self.subTest(changes=changes), self.assertRaisesMessage(IntegrityError, constraint):
                with transaction.atomic():
                    OutboxEvent.objects.update(**changes)


class OutboxTransactionTests(SimpleTestCase):
    def test_event_outside_a_transaction_is_refused(self):
        with self.assertRaisesMessage(transaction.TransactionManagementError, "inside the transaction"):
            save_to_outbox(order_created_event())
