from datetime import timedelta
from uuid import uuid4

from django.test import TestCase, override_settings
from django.utils import timezone

from notifications.models import Notification
from orders.tests.test_delivery_integration import LIFECYCLE_SETTINGS, DeliveryScenario

LIST = "/api/notifications/"


@override_settings(**LIFECYCLE_SETTINGS)
class NotificationAPITests(DeliveryScenario, TestCase):
    def setUp(self):
        super().setUp()
        self.order = self.place_delivery().order

    def notify(self, user, event_type="order.created", minutes=0):
        return Notification.objects.create(
            recipient=user, order=self.order, event_id=uuid4(), event_type=event_type, title="Title",
            message="Message", occurred_at=timezone.now() - timedelta(minutes=minutes),
        )

    def ids(self, role, query=""):
        response = self.get(role, LIST + query)
        self.assertEqual(response.status_code, 200)
        return [item["id"] for item in response.json()["results"]]

    def test_users_only_see_their_own_notifications_newest_first(self):
        older, newer = self.notify(self.customer, minutes=5), self.notify(self.customer)
        self.notify(self.dispatcher, "dispatch.escalated")
        result = self.get("customer", LIST).json()
        self.assertEqual((result["count"], [item["id"] for item in result["results"]]), (2, [newer.pk, older.pk]))
        self.assertEqual(result["results"][0], {
            "id": newer.pk, "event_id": str(newer.event_id), "event_type": "order.created", "category": "order",
            "title": "Title", "message": "Message", "order_id": self.order.pk, "delivery_id": self.order.delivery.pk,
            "occurred_at": newer.occurred_at.isoformat(), "read_at": None,
        })
        self.assert_error(self.client.get(LIST), 401)

    def test_list_can_be_narrowed_to_unread_and_to_a_category(self):
        order, delivery = self.notify(self.customer), self.notify(self.customer, "delivery.delivered", minutes=1)
        self.post("customer", f"{LIST}{order.pk}/read/")
        self.assertEqual(self.ids("customer", "?unread=true"), [delivery.pk])
        self.assertEqual(self.ids("customer", "?unread=false"), [order.pk])
        self.assertEqual(self.ids("customer", "?category=delivery"), [delivery.pk])
        self.assert_error(self.get("customer", f"{LIST}?category=unknown"), 400)

    def test_reading_a_notification_keeps_the_first_time(self):
        notification = self.notify(self.customer)
        self.notify(self.customer)
        first = self.post("customer", f"{LIST}{notification.pk}/read/")
        second = self.post("customer", f"{LIST}{notification.pk}/read/")
        self.assertEqual((first.status_code, first.json()["unread_count"]), (200, 1))
        self.assertIsNotNone(first.json()["notification"]["read_at"])
        self.assertEqual(first.json(), second.json())
        self.assertEqual(self.get("customer", f"{LIST}unread-count/").json(), {"unread_count": 1})

    def test_notification_of_somebody_else_does_not_exist(self):
        notification = self.notify(self.customer)
        self.assert_error(self.post("other_customer", f"{LIST}{notification.pk}/read/"), 404)
        notification.refresh_from_db()
        self.assertIsNone(notification.read_at)

    def test_marking_all_as_read_spares_what_arrived_in_the_meantime(self):
        seen, arrived = self.notify(self.customer), self.notify(self.customer)
        foreign = self.notify(self.other_customer)
        response = self.post("customer", f"{LIST}read-all/", {"up_to_id": seen.pk})
        self.assertEqual(response.json(), {"unread_count": 1})
        self.assertEqual(self.ids("customer", "?unread=true"), [arrived.pk])
        self.assertEqual(self.post("customer", f"{LIST}read-all/").json(), {"unread_count": 0})
        foreign.refresh_from_db()
        self.assertIsNone(foreign.read_at)
