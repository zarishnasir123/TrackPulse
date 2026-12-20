import json

from django.test import TestCase

from accounts.models import User
from events.event_types import EventType
from events.factory import build_order_cancelled_event, build_order_created_event
from events.routing import EventRoute, route_event
from orders.services import cancel_order, create_order
from orders.tests.test_orders import ORDER_DATA


class RealOrderEventTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(username="event_customer", email="event-customer@example.test")
        cls.order = create_order(cls.customer, ORDER_DATA)

    def test_created_event_describes_the_order_by_ids_only(self):
        event = build_order_created_event(self.order)

        self.assertEqual(event.payload, {"order_id": self.order.pk, "customer_id": self.customer.pk})
        self.assertEqual(event.occurred_at, self.order.created_at)
        self.assertEqual(route_event(event), EventRoute(topic="order-events", key=str(self.order.pk)))

        message = json.dumps(event.to_dict())
        for private_value in (
            self.order.pickup_address, self.order.dropoff_address, self.order.delivery_instructions, self.customer.email,
        ):
            self.assertNotIn(private_value, message)

    def test_cancelled_event_uses_the_real_cancellation_time(self):
        order = cancel_order(self.customer, self.order.pk)
        event = build_order_cancelled_event(order)

        self.assertEqual(event.event_type, EventType.ORDER_CANCELLED)
        self.assertEqual(event.payload, {"order_id": order.pk, "customer_id": self.customer.pk})
        self.assertEqual(event.occurred_at, order.delivery.cancelled_at)
        self.assertEqual(route_event(event), EventRoute(topic="order-events", key=str(order.pk)))
