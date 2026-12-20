"""Follows real deliveries through the API and feeds their saved events to the business consumers."""
import json
import random
from unittest.mock import patch

from django.db import DatabaseError
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from analytics.models import DailyAnalytics
from dispatch.models import DeliveryOffer, DispatchJob
from dispatch.scheduler import DispatchScheduler
from events.consumer_groups import CONSUMER_GROUPS
from events.idempotency import process_once
from events.models import OutboxEvent
from events.schemas import EventValidationError, parse_event
from events.factory import build_delivery_picked_up_event
from notifications.models import Notification
from orders.models import Delivery
from orders.tests.test_delivery_integration import DROPOFF, LIFECYCLE_SETTINGS, DeliveryScenario
from tracking.models import DeliveryTracking

BUSINESS_GROUPS = ("trackpulse-notifications-v1", "trackpulse-analytics-v1", "trackpulse-tracking-v1")


def consume(events):
    """Give the events to every business group, the way the consumers read them from Kafka."""
    for event in events:
        for group_id in BUSINESS_GROUPS:
            group = CONSUMER_GROUPS[group_id]
            if event.topic in group.topics:
                process_once(group, parse_event(json.dumps(event.payload)), topic=event.topic, partition=0, offset=event.pk)


@override_settings(**LIFECYCLE_SETTINGS)
class DeliveryEventTests(DeliveryScenario, TestCase):
    def deliver(self):
        delivery, _ = self.assigned_delivery()
        self.at_dropoff(delivery)
        otp = self.generate_code(delivery)["otp"]
        self.action(delivery, "complete", Delivery.Status.DELIVERED, data={"otp": otp})
        return Delivery.objects.get(pk=delivery.pk)

    def titles(self, user):
        return [notification.title for notification in Notification.objects.filter(recipient=user).order_by("occurred_at")]

    def test_every_step_saves_its_event_for_the_right_topic_and_key(self):
        delivery = self.deliver()
        events = [(event.event_type, event.topic, event.message_key) for event in OutboxEvent.objects.all()]
        order, key, rider = str(delivery.order_id), str(delivery.pk), str(self.rider.pk)
        location = ("rider.location.updated", "location-events", rider)
        self.assertEqual(events, [
            ("order.created", "order-events", order),
            location,
            ("assignment.offered", "dispatch-events", key),
            ("delivery.assigned", "delivery-events", key),
            location,
            ("delivery.picked_up", "delivery-events", key),
            location,
            ("delivery.delivered", "delivery-events", key),
        ])
        delivered = OutboxEvent.objects.last().payload
        self.assertEqual(delivered["payload"], {
            "delivery_id": delivery.pk, "order_id": delivery.order_id,
            "customer_id": self.customer.pk, "rider_id": self.rider.pk,
        })
        self.assertEqual(delivered["occurred_at"], delivery.delivered_at.isoformat().replace("+00:00", "Z"))

    def test_consumers_build_notifications_totals_and_tracking(self):
        delivery = self.deliver()
        # Everything arrives twice, because Kafka may deliver an event more than once.
        consume(list(OutboxEvent.objects.all()) * 2)

        self.assertEqual(
            self.titles(self.customer), ["Order confirmed", "Rider assigned", "Order on the way", "Order delivered"],
        )
        self.assertEqual(self.titles(self.rider.user), ["New delivery offer"])
        self.assertIn(f"#{delivery.order_id}", Notification.objects.filter(recipient=self.customer).first().message)

        totals = DailyAnalytics.objects.get()
        self.assertEqual(totals.date, timezone.localdate(delivery.order.created_at))
        self.assertEqual(
            (totals.total_orders, totals.cancelled_orders, totals.assigned_deliveries, totals.completed_deliveries),
            (1, 0, 1, 1),
        )
        tracking = DeliveryTracking.objects.get()
        self.assertEqual(
            (tracking.order_id, tracking.status, tracking.status_changed_at, tracking.rider),
            (delivery.order_id, "DELIVERED", delivery.delivered_at, self.rider),
        )

    def test_tracking_ends_the_same_in_any_order_of_arrival(self):
        self.deliver()
        events = list(OutboxEvent.objects.exclude(event_type="rider.location.updated"))
        for seed in range(5):
            with self.subTest(seed=seed):
                DeliveryTracking.objects.all().delete()
                random.Random(seed).shuffle(events)
                for event in events:
                    handler = CONSUMER_GROUPS["trackpulse-tracking-v1"].handlers.get(event.event_type)
                    if handler:
                        handler(parse_event(json.dumps(event.payload)))
                self.assertEqual(DeliveryTracking.objects.get().status, "DELIVERED")

    def test_tracking_follows_the_rider_until_the_delivery_ends(self):
        delivery, _ = self.assigned_delivery()
        self.at_dropoff(delivery)
        consume(OutboxEvent.objects.all())
        tracking = DeliveryTracking.objects.get()
        self.assertEqual((tracking.status, str(tracking.latitude), str(tracking.longitude)), ("PICKED_UP", *DROPOFF))

    def test_cancelled_order_is_counted_and_tracked(self):
        delivery = self.place_delivery()
        self.assertEqual(self.cancel(delivery).status_code, 200)
        consume(OutboxEvent.objects.all())
        totals = DailyAnalytics.objects.get()
        self.assertEqual((totals.total_orders, totals.cancelled_orders), (1, 1))
        self.assertEqual(DeliveryTracking.objects.get().status, "CANCELLED")

    def test_escalation_notifies_active_dispatchers_only(self):
        User.objects.create_user(
            username="former-dispatcher", email="former@example.test", role=User.Role.DISPATCHER, is_active=False,
        )
        delivery = self.place_delivery()
        now = timezone.now()
        DispatchJob.objects.update(next_retry_at=now, deadline_at=now)
        self.assertIsNone(DispatchScheduler().claim_next())

        event = OutboxEvent.objects.get(event_type="dispatch.escalated")
        self.assertEqual((event.topic, event.message_key), ("dispatch-events", str(delivery.pk)))
        self.assertEqual(event.payload["payload"]["reason"], "dispatch_deadline_reached")
        consume([event])
        notification = Notification.objects.get()
        self.assertEqual((notification.recipient, notification.title), (self.dispatcher, "Dispatch needs attention"))

    def test_business_step_fails_when_its_event_cannot_be_saved(self):
        delivery = self.place_delivery()
        offer = self.offer_next(delivery)
        self.sessions["rider"][0].raise_request_exception = False
        with patch.object(OutboxEvent.objects, "create", side_effect=DatabaseError("outbox unavailable")):
            self.assertEqual(self.post("rider", self.offer_url(offer)).status_code, 500)
        delivery.refresh_from_db()
        offer.refresh_from_db()
        self.assertEqual((delivery.status, delivery.assigned_rider), (Delivery.Status.PLACED, None))
        self.assertEqual(offer.status, DeliveryOffer.Status.PENDING)

    def test_step_that_has_not_happened_cannot_be_reported(self):
        delivery, _ = self.assigned_delivery()
        with self.assertRaisesMessage(EventValidationError, "has not reached"):
            build_delivery_picked_up_event(delivery)
