"""Event rules that need no database, so this file runs without creating a test database."""
import json
from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from events.event_types import AggregateType, EventType
from events.factory import (
    build_event, build_order_cancelled_event, build_order_created_event, build_rider_location_updated_event,
)
from events.routing import TOPIC_SETTINGS, route_event
from events.schemas import EventValidationError, parse_event
from events.telemetry import publish_telemetry
from orders.models import Delivery, Order
from tracking.positions import RiderPosition


def order_created(**changes):
    values = {
        "event_type": EventType.ORDER_CREATED,
        "aggregate_type": AggregateType.ORDER,
        "aggregate_id": 101,
        "payload": {"order_id": 101, "customer_id": 5},
    }
    return build_event(**(values | changes))


class EventEnvelopeTests(SimpleTestCase):
    def test_message_has_the_agreed_structure(self):
        event = order_created(occurred_at=datetime(2026, 12, 20, 6, 30, tzinfo=UTC))
        message = json.loads(json.dumps(event.to_dict()))

        self.assertEqual(UUID(message.pop("event_id")), event.event_id)
        self.assertEqual(message, {
            "event_type": "order.created",
            "event_version": 1,
            "occurred_at": "2026-12-20T06:30:00.000000Z",
            "source": "trackpulse",
            "aggregate_type": "order",
            "aggregate_id": "101",
            "payload": {"order_id": 101, "customer_id": 5},
        })

    def test_local_time_is_converted_to_utc(self):
        karachi = timezone(timedelta(hours=5))
        event = order_created(occurred_at=datetime(2026, 12, 20, 11, 30, tzinfo=karachi))
        self.assertEqual(event.to_dict()["occurred_at"], "2026-12-20T06:30:00.000000Z")

    def test_current_time_is_used_when_none_is_given(self):
        before = datetime.now(UTC)
        event = order_created()
        self.assertTrue(before <= event.occurred_at <= datetime.now(UTC))

    def test_time_without_a_zone_is_rejected(self):
        with self.assertRaisesMessage(EventValidationError, "time zone"):
            order_created(occurred_at=datetime(2026, 12, 20, 6, 30))

    def test_later_changes_to_the_callers_payload_do_not_change_the_event(self):
        payload = {"order_id": 101, "customer_id": 5}
        event = order_created(payload=payload)
        payload["order_id"] = 999
        self.assertEqual(event.payload["order_id"], 101)


class PayloadValidationTests(SimpleTestCase):
    def test_missing_field_is_rejected(self):
        with self.assertRaisesMessage(EventValidationError, "missing fields ['customer_id']"):
            order_created(payload={"order_id": 101})

    def test_unexpected_field_is_rejected_without_showing_its_value(self):
        with self.assertRaises(EventValidationError) as raised:
            order_created(payload={"order_id": 101, "customer_id": 5, "password": "do-not-log-me"})
        self.assertIn("unexpected fields ['password']", str(raised.exception))
        self.assertNotIn("do-not-log-me", str(raised.exception))

    def test_wrong_type_is_rejected(self):
        for value in ("101", None, True, 101.0):
            with self.subTest(value=value), self.assertRaisesMessage(EventValidationError, "order_id must be int"):
                order_created(payload={"order_id": value, "customer_id": 5})

    def test_unknown_event_type_is_rejected(self):
        with self.assertRaisesMessage(EventValidationError, "No payload schema"):
            order_created(event_type="order.creatd")

    def test_event_type_without_a_schema_is_rejected(self):
        with patch.dict("events.schemas.PAYLOAD_SCHEMAS", clear=True):
            with self.assertRaisesMessage(EventValidationError, "No payload schema"):
                order_created()

    def test_missing_aggregate_id_is_rejected(self):
        for value in (None, ""):
            with self.subTest(value=value), self.assertRaisesMessage(EventValidationError, "aggregate_id"):
                order_created(aggregate_id=value)


class OrderEventTests(SimpleTestCase):
    def setUp(self):
        self.created_at = datetime(2026, 12, 20, 6, 30, tzinfo=UTC)
        self.order = Order(pk=101, customer_id=5, created_at=self.created_at)
        # Linking the delivery also fills order.delivery, so these tests need no query.
        self.delivery = Delivery(order=self.order)

    def test_unsaved_order_cannot_produce_an_event(self):
        with self.assertRaisesMessage(EventValidationError, "order_id must be int"):
            build_order_created_event(Order(customer_id=5))

    def test_open_order_cannot_produce_a_cancelled_event(self):
        with self.assertRaisesMessage(EventValidationError, "Only a cancelled order"):
            build_order_cancelled_event(self.order)

    def test_created_and_cancelled_events_have_different_ids_but_the_same_route(self):
        self.delivery.cancelled_at = self.created_at + timedelta(minutes=5)
        created = build_order_created_event(self.order)
        cancelled = build_order_cancelled_event(self.order)

        self.assertEqual(cancelled.event_type, EventType.ORDER_CANCELLED)
        self.assertEqual(cancelled.occurred_at, self.delivery.cancelled_at)
        self.assertNotEqual(created.event_id, cancelled.event_id)
        self.assertEqual(route_event(created), route_event(cancelled))
        self.assertEqual(route_event(cancelled).key, "101")


class RiderLocationEventTests(SimpleTestCase):
    def event(self, **changes):
        at = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
        reading = {
            "rider_id": 101, "latitude": 32.1877, "longitude": 74.1945, "recorded_at": at, "received_at": at,
            "accuracy_meters": 12.5,
        }
        return build_rider_location_updated_event(RiderPosition(**{**reading, **changes}))

    def test_same_reading_always_gets_the_same_event_id(self):
        first = self.event()
        sent_again = self.event(received_at=first.occurred_at + timedelta(seconds=4))
        self.assertEqual(first.event_id, sent_again.event_id)
        self.assertEqual(route_event(first).key, "101")
        for changes in ({"rider_id": 102}, {"recorded_at": first.occurred_at + timedelta(milliseconds=1)}):
            with self.subTest(changes=changes):
                self.assertNotEqual(self.event(**changes).event_id, first.event_id)

    def test_accuracy_is_a_number_or_missing(self):
        for value in (12.5, None):
            event = self.event(accuracy_meters=value)
            self.assertEqual(parse_event(json.dumps(event.to_dict())), event)
        with self.assertRaisesMessage(EventValidationError, "accuracy_meters must be float or NoneType"):
            self.event(accuracy_meters="12")

    def test_business_event_cannot_skip_the_outbox(self):
        with self.assertRaisesMessage(ValueError, "must be saved to the outbox"):
            publish_telemetry(order_created())


class EventRoutingTests(SimpleTestCase):
    def test_each_event_type_goes_to_its_topic(self):
        expected = {
            settings.KAFKA_ORDER_TOPIC: {EventType.ORDER_CREATED, EventType.ORDER_CANCELLED},
            settings.KAFKA_DISPATCH_TOPIC: {EventType.ASSIGNMENT_OFFERED, EventType.DISPATCH_ESCALATED},
            settings.KAFKA_DELIVERY_TOPIC: {
                EventType.DELIVERY_ASSIGNED, EventType.DELIVERY_PICKED_UP, EventType.DELIVERY_DELIVERED,
            },
            settings.KAFKA_LOCATION_TOPIC: {EventType.RIDER_LOCATION_UPDATED},
        }
        actual = {}
        for event_type in EventType:
            route = route_event(SimpleNamespace(event_type=event_type, aggregate_id="7"))
            self.assertEqual(route.key, "7")
            actual.setdefault(route.topic, set()).add(event_type)
        self.assertEqual(actual, expected)
        self.assertEqual(set(TOPIC_SETTINGS), set(EventType))

    @override_settings(KAFKA_ORDER_TOPIC="staging-order-events")
    def test_topic_name_comes_from_settings(self):
        self.assertEqual(route_event(order_created()).topic, "staging-order-events")
