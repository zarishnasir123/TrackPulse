from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import RiderProfile, User
from accounts.services import start_session
from tracking.location_store import latest_positions, save_if_newer
from tracking.positions import RiderPosition


TEST_PASSWORD = "River-Transit-Example-313!"
ORDER_DATA = {
    "pickup_address": "Warehouse A",
    "pickup_latitude": "31.520400",
    "pickup_longitude": "74.358700",
    "dropoff_address": "Office B",
    "dropoff_latitude": "31.481000",
    "dropoff_longitude": "74.326000",
    "description": "Sample parcel",
    "delivery_instructions": "Use the reception desk",
}


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class DispatcherMonitoringTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = cls.create_user("customer", User.Role.CUSTOMER)
        cls.other_customer = cls.create_user("other_customer", User.Role.CUSTOMER)
        cls.dispatcher = cls.create_user("dispatcher", User.Role.DISPATCHER)
        cls.admin = cls.create_user("admin", User.Role.ADMIN)

    @staticmethod
    def create_user(username, role, *, is_active=True):
        return User.objects.create_user(
            username=username,
            email=f"{username}@example.test",
            password=TEST_PASSWORD,
            role=role,
            is_active=is_active,
        )

    def client_for(self, user):
        _, pair = start_session(user.email, TEST_PASSWORD, "Dispatch monitoring test")
        return Client(enforce_csrf_checks=True, HTTP_AUTHORIZATION=f"Bearer {pair.access_token}")

    def create_order(self, client):
        csrf = client.get(reverse("accounts:csrf")).json()["csrf_token"]
        response = client.post(
            "/api/orders/",
            ORDER_DATA,
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(response.status_code, 201)
        return response.json()["order"]["id"]

    def test_monitoring_requires_bearer_and_dispatch_or_admin_role(self):
        customer = self.client_for(self.customer)
        admin = self.client_for(self.admin)
        for name in ("dispatch:orders", "dispatch:riders"):
            with self.subTest(name=name):
                url = reverse(name)
                self.assertEqual(self.client.get(url).status_code, 401)
                self.assertEqual(customer.get(url).status_code, 403)
                self.assertEqual(admin.get(url).status_code, 200)

    def test_orders_default_to_placed_and_allow_cross_customer_filters(self):
        customer = self.client_for(self.customer)
        first = self.create_order(customer)
        second = self.create_order(self.client_for(self.other_customer))
        cancelled = self.create_order(customer)
        csrf = customer.get(reverse("accounts:csrf")).json()["csrf_token"]
        response = customer.post(f"/api/orders/{cancelled}/cancel/", HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(response.status_code, 200)

        dispatcher = self.client_for(self.dispatcher)
        url = reverse("dispatch:orders")
        pending = dispatcher.get(url, {"page_size": 1}).json()
        self.assertEqual(pending["count"], 2)
        self.assertEqual(pending["page"], 1)
        self.assertEqual(pending["page_size"], 1)
        self.assertEqual([item["id"] for item in pending["results"]], [second])

        owned = dispatcher.get(url, {"customer_id": self.customer.pk}).json()
        self.assertEqual([item["id"] for item in owned["results"]], [first])
        results = dispatcher.get(url, {"status": "CANCELLED"}).json()["results"]
        self.assertEqual([item["id"] for item in results], [cancelled])
        self.assertEqual(dispatcher.get(url, {"status": "ALL"}).json()["count"], 3)

    def test_rider_filters_only_include_active_rider_accounts(self):
        rider = self.create_user("rider", User.Role.RIDER)
        RiderProfile.objects.create(user=rider, vehicle_type="MOTORCYCLE", is_online=True)
        offline = self.create_user("offline_rider", User.Role.RIDER)
        RiderProfile.objects.create(user=offline, vehicle_type="BICYCLE")
        inactive = self.create_user("inactive_rider", User.Role.RIDER, is_active=False)
        RiderProfile.objects.create(user=inactive, vehicle_type="MOTORCYCLE", is_online=True)
        former = self.create_user("former_rider", User.Role.RIDER)
        RiderProfile.objects.create(user=former, vehicle_type="MOTORCYCLE", is_online=True)
        User.objects.filter(pk=former.pk).update(role=User.Role.CUSTOMER)

        dispatcher = self.client_for(self.dispatcher)
        url = reverse("dispatch:riders")
        first_page = dispatcher.get(url, {"page_size": 1, "page": 1}).json()
        second_page = dispatcher.get(url, {"page_size": 1, "page": 2}).json()
        self.assertEqual(first_page["count"], 2)
        self.assertEqual([profile["user_id"] for profile in first_page["results"]], [rider.pk])
        self.assertEqual([profile["user_id"] for profile in second_page["results"]], [offline.pk])
        response = dispatcher.get(
            url, {"is_online": "true", "vehicle_type": "MOTORCYCLE", "availability_status": "AVAILABLE"}
        )
        self.assertEqual(response.status_code, 200)
        profiles = response.json()["results"]
        self.assertEqual([profile["user_id"] for profile in profiles], [rider.pk])
        self.assertIsNone(profiles[0]["latest_location"])

    def test_rider_list_reads_all_live_positions_in_one_go(self):
        now = timezone.now()
        for number in range(3):
            rider = RiderProfile.objects.create(user=self.create_user(f"live_rider_{number}", User.Role.RIDER))
            save_if_newer(RiderPosition(rider.pk, 31.0 + number, 74.0, recorded_at=now, received_at=now))
        dispatcher = self.client_for(self.dispatcher)
        with patch("tracking.selectors.latest_positions", wraps=latest_positions) as read:
            riders = dispatcher.get(reverse("dispatch:riders")).json()["results"]
        self.assertEqual(read.call_count, 1)
        self.assertEqual(
            [rider["latest_location"]["latitude"] for rider in riders], ["31.000000", "32.000000", "33.000000"],
        )

    def test_invalid_filters_and_pagination_return_field_errors(self):
        dispatcher = self.client_for(self.dispatcher)
        for name, query, field in (
            ("dispatch:orders", {"status": "UNKNOWN"}, "status"),
            ("dispatch:orders", {"customer_id": "-1"}, "customer_id"),
            ("dispatch:orders", {"page": "0"}, "page"),
            ("dispatch:riders", {"is_online": "maybe"}, "is_online"),
            ("dispatch:riders", {"page_size": "101"}, "page_size"),
        ):
            with self.subTest(name=name, field=field):
                response = dispatcher.get(reverse(name), query)
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json()["error"]["fields"])
