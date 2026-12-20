from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.db import IntegrityError, connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from accounts.models import RiderProfile, User
from accounts.tests.test_jwt import PASSWORD, csrf_token, get_api, new_client, post_json
from orders.models import Delivery, DeliveryStatusHistory, Order
from orders.services import OrderNotCancellable, cancel_order, create_order


ORDER_DATA = {
    "pickup_address": "Restaurant A",
    "pickup_latitude": 31.5204,
    "pickup_longitude": 74.3587,
    "dropoff_address": "Customer's home",
    "dropoff_latitude": 31.529,
    "dropoff_longitude": 74.3902,
    "description": "Small package",
    "delivery_instructions": "Call on arrival",
}


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class OrderAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            username="order_customer", email="customer-orders@example.test", password=PASSWORD,
        )
        cls.other = User.objects.create_user(
            username="other_customer", email="other-orders@example.test", password=PASSWORD,
        )
        cls.rider = User.objects.create_user(
            username="order_rider", email="rider-orders@example.test", password=PASSWORD,
            role=User.Role.RIDER,
        )

    def setUp(self):
        self.client = new_client()
        self.order_list = reverse("orders:orders")
        self.access_token = self.login(self.customer)

    def login(self, user):
        response = post_json(self.client, reverse("accounts:login"), {"email": user.email, "password": PASSWORD})
        self.assertEqual(response.status_code, 200)
        return response.json()["access_token"]

    def create(self, data=None):
        if data is None:
            data = ORDER_DATA
        return post_json(self.client, self.order_list, data, self.access_token)

    def test_order_creation_creates_delivery_and_initial_history(self):
        response = self.create()
        self.assertEqual(response.status_code, 201)
        order_data = response.json()["order"]
        self.assertEqual(order_data["customer_id"], self.customer.pk)
        self.assertEqual(order_data["pickup_latitude"], "31.520400")
        self.assertEqual(order_data["delivery"]["status"], Delivery.Status.PLACED)
        self.assertIsNone(order_data["delivery"]["assigned_at"])
        self.assertIsNone(order_data["delivery"]["assigned_rider_id"])

        order = Order.objects.get(pk=order_data["id"])
        self.assertEqual(order.delivery.pk, order_data["delivery"]["id"])
        initial = order.delivery.status_history.get()
        self.assertEqual(initial.actor, self.customer)
        self.assertIsNone(initial.previous_status)
        self.assertEqual(initial.new_status, Delivery.Status.PLACED)
        self.assertEqual(initial.source, DeliveryStatusHistory.Source.CUSTOMER)
        self.assertEqual(initial.created_at, order.delivery.created_at)

        detail = get_api(self.client, reverse("orders:detail", args=(order.pk,)), self.access_token)
        self.assertEqual(detail.status_code, 200)
        history = detail.json()["order"]["delivery"]["status_history"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["new_status"], Delivery.Status.PLACED)
        self.assertEqual(history[0]["actor_id"], self.customer.pk)

    def test_customer_lists_and_reads_the_confirmed_assignment(self):
        order = create_order(self.customer, ORDER_DATA)
        rider = RiderProfile.objects.create(user=self.rider)
        order.delivery.assigned_rider = rider
        order.delivery.assigned_at = timezone.now()
        order.delivery.status = Delivery.Status.ASSIGNED
        order.delivery.save(update_fields=["assigned_rider", "assigned_at", "status"])
        DeliveryStatusHistory.objects.create(
            delivery=order.delivery, previous_status=Delivery.Status.PLACED,
            new_status=Delivery.Status.ASSIGNED, actor=self.rider,
        )

        listed = get_api(self.client, self.order_list, self.access_token).json()["results"][0]["delivery"]
        detail_url = reverse("orders:detail", args=(order.pk,))
        detail = get_api(self.client, detail_url, self.access_token).json()["order"]["delivery"]
        for payload in (listed, detail):
            self.assertEqual(payload["status"], Delivery.Status.ASSIGNED)
            self.assertEqual(payload["assigned_rider_id"], rider.pk)
            self.assertTrue(payload["assigned_at"])
            # Enough to recognise the rider at the door, and nothing else about their account.
            self.assertEqual(payload["assigned_rider"], {
                "id": rider.pk, "name": self.rider.username, "vehicle_type": rider.vehicle_type,
            })
        self.assertEqual([item["new_status"] for item in detail["status_history"]], ["PLACED", "ASSIGNED"])
        self.assertEqual(get_api(self.client, detail_url, self.login(self.other)).status_code, 404)


    def test_order_stores_optional_text_as_empty_when_omitted(self):
        payload = {key: value for key, value in ORDER_DATA.items() if key not in {
            "description", "delivery_instructions",
        }}
        response = self.create(payload)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["order"]["description"], "")
        self.assertEqual(response.json()["order"]["delivery_instructions"], "")

    def test_invalid_coordinates_and_client_owned_fields_are_rejected(self):
        for overrides in (
            {"pickup_latitude": 91},
            {"dropoff_longitude": -180.000001},
            {"dropoff_latitude": 10.1234567},
            {"pickup_address": "   "},
            {"customer_id": self.other.pk},
            {"status": "DELIVERED"},
        ):
            with self.subTest(overrides=overrides):
                response = self.create({**ORDER_DATA, **overrides})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["error"]["code"], "validation_error")
        self.assertFalse(Order.objects.exists())
        self.assertFalse(Delivery.objects.exists())

    def test_order_detail_rejects_generic_status_updates(self):
        order = create_order(self.customer, ORDER_DATA)
        response = self.client.patch(
            reverse("orders:detail", args=(order.pk,)),
            {"status": Delivery.Status.DELIVERED},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf_token(self.client),
            HTTP_AUTHORIZATION=f"Bearer {self.access_token}",
        )

        self.assertEqual(response.status_code, 405)
        self.assertEqual(response.headers["Allow"], "GET")
        order.delivery.refresh_from_db()
        self.assertEqual(order.delivery.status, Delivery.Status.PLACED)

    def test_order_list_and_create_require_customer_role(self):
        anonymous = new_client()
        self.assertEqual(anonymous.get(self.order_list).status_code, 401)
        rider_token = self.login(self.rider)
        self.assertEqual(get_api(self.client, self.order_list, rider_token).status_code, 403)
        self.assertEqual(
            post_json(self.client, self.order_list, ORDER_DATA, rider_token).status_code, 403
        )

    def test_order_writes_require_csrf(self):
        response = self.client.post(
            self.order_list, ORDER_DATA, content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.access_token}",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "csrf_failed")
        self.assertFalse(Order.objects.exists())

    def test_order_list_read_and_cancel_are_scoped_to_customer(self):
        own = create_order(self.customer, ORDER_DATA)
        foreign = create_order(self.other, ORDER_DATA)
        response = get_api(self.client, self.order_list, self.access_token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)
        self.assertEqual([row["id"] for row in response.json()["results"]], [own.pk])

        detail = get_api(self.client, reverse("orders:detail", args=(foreign.pk,)), self.access_token)
        self.assertEqual(detail.status_code, 404)
        cancelled = post_json(
            self.client, reverse("orders:cancel", args=(foreign.pk,)), "", self.access_token,
        )
        self.assertEqual(cancelled.status_code, 404)
        self.assertEqual(cancelled.json()["error"]["code"], "resource_not_found")
        foreign.delivery.refresh_from_db()
        self.assertEqual(foreign.delivery.status, Delivery.Status.PLACED)

    def test_order_list_is_paginated_and_filtered_by_delivery_status(self):
        first = create_order(self.customer, ORDER_DATA)
        second = create_order(self.customer, ORDER_DATA)
        cancelled = create_order(self.customer, ORDER_DATA)
        cancel_order(self.customer, cancelled.pk)

        response = get_api(
            self.client, f"{self.order_list}?status=PLACED&page=2&page_size=1", self.access_token,
        )
        self.assertEqual(response.status_code, 200)
        page = response.json()
        self.assertEqual(page["count"], 2)
        self.assertEqual(page["page"], 2)
        self.assertEqual(page["page_size"], 1)
        self.assertEqual([row["id"] for row in page["results"]], [first.pk])
        first_page = get_api(
            self.client, f"{self.order_list}?status=PLACED&page_size=1", self.access_token,
        )
        self.assertEqual([row["id"] for row in first_page.json()["results"]], [second.pk])
        invalid = get_api(self.client, f"{self.order_list}?status=UNKNOWN", self.access_token)
        self.assertEqual(invalid.status_code, 400)

    def test_cancel_placed_order_sets_timestamp_and_records_transition_once(self):
        order = create_order(self.customer, ORDER_DATA)
        url = reverse("orders:cancel", args=(order.pk,))

        response = post_json(self.client, url, "", self.access_token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["order"]["delivery"]["status"], Delivery.Status.CANCELLED)
        order.delivery.refresh_from_db()
        self.assertIsNotNone(order.delivery.cancelled_at)
        transition = order.delivery.status_history.get(new_status=Delivery.Status.CANCELLED)
        self.assertEqual(transition.previous_status, Delivery.Status.PLACED)
        self.assertEqual(transition.actor, self.customer)
        self.assertEqual(transition.source, DeliveryStatusHistory.Source.CUSTOMER)
        self.assertEqual(transition.created_at, order.delivery.cancelled_at)

        repeated = post_json(self.client, url, "", self.access_token)
        self.assertEqual(repeated.status_code, 409)
        self.assertEqual(repeated.json()["error"]["code"], "order_not_cancellable")
        self.assertEqual(order.delivery.status_history.count(), 2)

    def test_inconsistent_unassigned_and_post_pickup_orders_cannot_be_cancelled(self):
        for status in (Delivery.Status.PLACED, Delivery.Status.PICKED_UP):
            with self.subTest(status=status):
                order = create_order(self.customer, ORDER_DATA)
                Delivery.objects.filter(order=order).update(status=status, assigned_at=timezone.now())
                response = post_json(
                    self.client, reverse("orders:cancel", args=(order.pk,)), "", self.access_token,
                )
                self.assertEqual(response.status_code, 409)
                self.assertEqual(response.json()["error"]["code"], "order_not_cancellable")
                order.delivery.refresh_from_db()
                self.assertEqual(order.delivery.status, status)
                self.assertIsNone(order.delivery.cancelled_at)
                self.assertEqual(order.delivery.status_history.count(), 1)


class OrderTransactionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(username="transaction_customer")

    def test_create_rolls_back_order_and_delivery_if_initial_history_fails(self):
        with patch("orders.delivery_transitions.DeliveryStatusHistory.objects.create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                create_order(self.customer, ORDER_DATA)
        self.assertFalse(Order.objects.exists())
        self.assertFalse(Delivery.objects.exists())
        self.assertFalse(DeliveryStatusHistory.objects.exists())

    def test_cancel_rolls_back_status_if_cancellation_history_fails(self):
        order = create_order(self.customer, ORDER_DATA)
        with patch("orders.delivery_transitions.DeliveryStatusHistory.objects.create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                cancel_order(self.customer, order.pk)
        order.delivery.refresh_from_db()
        self.assertEqual(order.delivery.status, Delivery.Status.PLACED)
        self.assertIsNone(order.delivery.cancelled_at)
        self.assertEqual(order.delivery.status_history.count(), 1)

    def test_database_enforces_coordinate_range_and_one_delivery_per_order(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Order.objects.create(customer=self.customer, **{**ORDER_DATA, "pickup_latitude": 91})
        order = create_order(self.customer, ORDER_DATA)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Delivery.objects.create(order=order)


@skipUnlessDBFeature("has_select_for_update")
class ConcurrentCancellationTests(TransactionTestCase):
    def test_competing_cancel_requests_only_record_one_transition(self):
        customer = User.objects.create_user(username="concurrent_customer")
        order = create_order(customer, ORDER_DATA)
        start = Barrier(2)

        def attempt():
            try:
                start.wait(timeout=5)
                cancel_order(customer, order.pk)
                return "cancelled"
            except OrderNotCancellable:
                return "conflict"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            attempts = [executor.submit(attempt) for _ in range(2)]
            outcomes = [future.result(timeout=20) for future in attempts]
        self.assertCountEqual(outcomes, ["cancelled", "conflict"])
        self.assertEqual(order.delivery.status_history.filter(new_status=Delivery.Status.CANCELLED).count(), 1)
