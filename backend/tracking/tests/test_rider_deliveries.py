import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from uuid import UUID

from django.db import connection, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import AuthSession, User
from accounts.tests.test_jwt import PASSWORD, csrf_token, get_api, new_client, post_json
from orders.models import Delivery, DeliveryStatusHistory
from orders.services import create_order
from orders.tests.test_delivery_transitions import create_assigned_delivery
from orders.tests.test_orders import ORDER_DATA
from tracking.services import report_rider_location


DELIVERY_FIELDS = {
    "id", "order_id", "status", "pickup_address", "pickup_latitude", "pickup_longitude",
    "dropoff_address", "dropoff_latitude", "dropoff_longitude", "delivery_instructions",
    "available_actions", "created_at", "assigned_at", "picked_up_at", "delivered_at", "cancelled_at", "returned_at",
}
HISTORY_FIELDS = {"event_id", "previous_status", "new_status", "source", "created_at"}
ACTIONS = [
    "start-pickup", "arrive-pickup", "confirm-pickup", "start-transit", "arrive-dropoff", "complete",
]
FAST_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


def rider_delivery_url(name, delivery_id=None):
    kwargs = {} if delivery_id is None else {"delivery_id": delivery_id}
    return reverse(f"rider-deliveries:{name}", kwargs=kwargs)


def make_test_login(user):
    user.email = f"{user.username}@example.test"
    user.set_password(PASSWORD)
    user.save(update_fields=("email", "password"))
    return user


def login(client, user):
    response = post_json(client, reverse("accounts:login"), {"email": user.email, "password": PASSWORD})
    if response.status_code != 200:
        raise AssertionError(f"Fixture login returned HTTP {response.status_code}.")
    return response.json()["access_token"]


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class RiderDeliveryAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer, cls.actor, cls.rider, cls.delivery = create_assigned_delivery("delivery-api")
        _, cls.other_actor, _, cls.foreign_delivery = create_assigned_delivery("foreign-delivery-api")
        cls.dispatcher = User.objects.create_user(username="delivery-api-dispatcher", role=User.Role.DISPATCHER)
        for user in (cls.customer, cls.actor, cls.other_actor, cls.dispatcher):
            make_test_login(user)
        cls.placed = create_order(cls.customer, ORDER_DATA).delivery
        cls.completed = create_order(cls.customer, ORDER_DATA).delivery
        cls.completed.status = Delivery.Status.DELIVERED
        cls.completed.assigned_rider = cls.rider
        cls.completed.assigned_at = cls.delivery.assigned_at
        cls.completed.picked_up_at = cls.delivery.assigned_at
        cls.completed.delivered_at = cls.delivery.assigned_at
        cls.completed.save(update_fields=(
            "status", "assigned_rider", "assigned_at", "picked_up_at", "delivered_at",
        ))

    def setUp(self):
        self.client = new_client()
        self.token = login(self.client, self.actor)

    def action(self, name, *, delivery_id=None, body=b"{}", content_type="application/json", include_csrf=True):
        url = rider_delivery_url(name, self.delivery.pk if delivery_id is None else delivery_id)
        headers = {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}
        if include_csrf:
            headers["HTTP_X_CSRFTOKEN"] = csrf_token(self.client)
        return self.client.generic("POST", url, data=body, content_type=content_type, **headers)

    def assert_error_status(self, response, status, code=None):
        self.assertEqual(response.status_code, status)
        if code is not None:
            self.assertEqual(response.json()["error"]["code"], code)

    def assert_action_status(self, name, target):
        response = self.action(name)
        self.assertEqual(response.status_code, 200)
        payload = response.json()["delivery"]
        self.assertEqual(payload["id"], self.delivery.pk)
        self.assertEqual(payload["status"], target)
        return payload

    def test_namespace_preserves_requested_routes(self):
        self.assertEqual(rider_delivery_url("active"), "/api/rider/deliveries/active/")
        self.assertEqual(rider_delivery_url("list"), "/api/rider/deliveries/")
        prefix = f"/api/rider/deliveries/{self.delivery.pk}/"
        self.assertEqual(rider_delivery_url("detail", self.delivery.pk), prefix)
        for name in ("history", *ACTIONS):
            with self.subTest(name=name):
                self.assertEqual(rider_delivery_url(name, self.delivery.pk), f"{prefix}{name}/")

    def test_reads_show_only_rider_owned_delivery_and_public_history_fields(self):
        active = get_api(self.client, rider_delivery_url("active"), self.token)
        self.assertEqual(active.status_code, 200)
        payload = active.json()["delivery"]
        self.assertEqual(set(payload), DELIVERY_FIELDS)
        self.assertEqual(payload["id"], self.delivery.pk)
        self.assertEqual(payload["order_id"], self.delivery.order_id)
        self.assertEqual(payload["status"], Delivery.Status.ASSIGNED)
        self.assertEqual(payload["available_actions"], ["start-pickup", "report-exception"])
        self.assertEqual(payload["delivery_instructions"], ORDER_DATA["delivery_instructions"])

        detail = get_api(self.client, rider_delivery_url("detail", self.delivery.pk), self.token)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json(), active.json())

        all_deliveries = get_api(self.client, rider_delivery_url("list"), self.token)
        self.assertEqual(all_deliveries.status_code, 200)
        page = all_deliveries.json()
        self.assertEqual(set(page), {"count", "page", "page_size", "results"})
        listed_ids = {item["id"] for item in page["results"]}
        self.assertIn(self.completed.pk, listed_ids)
        self.assertTrue(listed_ids <= {self.delivery.pk, self.completed.pk})
        self.assertEqual(page["count"], len(listed_ids))

        url = rider_delivery_url("history", self.delivery.pk)
        history = get_api(self.client, f"{url}?page_size=1&page=2", self.token)
        self.assertEqual(history.status_code, 200)
        events = history.json()
        self.assertEqual(set(events), {"count", "page", "page_size", "results"})
        self.assertEqual((events["count"], events["page"], events["page_size"]), (2, 2, 1))
        event = events["results"][0]
        self.assertEqual(set(event), HISTORY_FIELDS)
        self.assertEqual(event["previous_status"], Delivery.Status.PLACED)
        self.assertEqual(event["new_status"], Delivery.Status.ASSIGNED)
        self.assertEqual(event["source"], DeliveryStatusHistory.Source.RIDER)
        self.assertTrue(event["created_at"])
        self.assertIsInstance(UUID(event["event_id"]), UUID)

    def test_active_returns_null_when_rider_has_only_completed_deliveries(self):
        Delivery.objects.filter(pk=self.delivery.pk).update(
            status=Delivery.Status.DELIVERED, delivered_at=timezone.now(),
        )
        response = get_api(self.client, rider_delivery_url("active"), self.token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"delivery": None})

    def test_jwt_session_and_rider_role_are_checked_for_reads_and_actions(self):
        reads = [
            rider_delivery_url("active"), rider_delivery_url("list"),
            rider_delivery_url("detail", self.delivery.pk), rider_delivery_url("history", self.delivery.pk),
        ]
        action = rider_delivery_url("start-pickup", self.delivery.pk)
        for url in reads:
            with self.subTest(url=url):
                denied = self.client.get(url)
                self.assert_error_status(denied, 401)
                self.assertEqual(denied.headers["WWW-Authenticate"], "Bearer")
        self.assert_error_status(post_json(self.client, action, {}), 401)

        for user in (self.customer, self.dispatcher):
            with self.subTest(role=user.role):
                caller = new_client()
                token = login(caller, user)
                for url in reads:
                    self.assert_error_status(get_api(caller, url, token), 403)
                self.assert_error_status(post_json(caller, action, {}, token), 403)

        AuthSession.objects.filter(user=self.actor, revoked_at__isnull=True).update(revoked_at=timezone.now())
        self.assert_error_status(get_api(self.client, reads[0], self.token), 401)
        self.assert_error_status(post_json(self.client, action, {}, self.token), 401)
        self.assertEqual(self.delivery.status_history.count(), 2)

    def test_foreign_unassigned_and_missing_objects_are_identically_hidden(self):
        missing_id = max(self.placed.pk, self.completed.pk, self.foreign_delivery.pk) + 100
        for name in ("detail", "history", *ACTIONS):
            with self.subTest(name=name):
                def request(delivery_id):
                    if name in ACTIONS:
                        body = b'{"otp":"012345"}' if name == "complete" else b"{}"
                        return self.action(name, delivery_id=delivery_id, body=body)
                    return get_api(self.client, rider_delivery_url(name, delivery_id), self.token)

                missing = request(missing_id)
                self.assert_error_status(missing, 404)
                for delivery in (self.foreign_delivery, self.placed):
                    hidden = request(delivery.pk)
                    self.assert_error_status(hidden, 404)
                    self.assertEqual(hidden.json(), missing.json())
        self.assertEqual(self.foreign_delivery.status_history.count(), 2)

    def test_actions_require_csrf_and_reject_client_controlled_fields(self):
        self.assert_error_status(self.action("start-pickup", include_csrf=False), 403, "csrf_failed")
        for body in (
            b'{"delivery_id":12}', b'{"rider_id":12}', b'{"status":"DELIVERED"}',
            b'{"latitude":32.1}', b'{"reason":"custom"}', b'{',
        ):
            with self.subTest(body=body):
                self.assert_error_status(self.action("start-pickup", body=body), 400)
        self.assert_error_status(self.action("start-pickup", body=b"{}", content_type="text/plain"), 415)
        self.assertEqual(self.delivery.status_history.count(), 2)
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.status, Delivery.Status.ASSIGNED)

    def test_generic_patch_and_out_of_order_actions_cannot_advance_delivery(self):
        response = self.client.patch(
            rider_delivery_url("detail", self.delivery.pk),
            {"status": Delivery.Status.DELIVERED},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.token}",
            HTTP_X_CSRFTOKEN=csrf_token(self.client),
        )
        self.assert_error_status(response, 405)
        for action in ("confirm-pickup", "start-transit"):
            with self.subTest(action=action):
                self.assert_error_status(self.action(action), 409, "invalid_delivery_transition")
        self.assertEqual(self.delivery.status_history.count(), 2)
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.status, Delivery.Status.ASSIGNED)

    def test_empty_and_empty_json_requests_are_idempotent(self):
        first = self.action("start-pickup", body=b"", content_type="")
        repeated = self.action("start-pickup", body=b"{}")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(first.json(), repeated.json())
        self.assertEqual(first.json()["delivery"]["status"], Delivery.Status.EN_ROUTE_TO_PICKUP)
        self.assertEqual(self.delivery.status_history.filter(new_status=Delivery.Status.EN_ROUTE_TO_PICKUP).count(), 1)
        self.assertEqual(self.delivery.status_history.count(), 3)

    def test_pickup_and_dropoff_require_valid_gps_and_preserve_the_ordered_workflow(self):
        started = self.assert_action_status("start-pickup", Delivery.Status.EN_ROUTE_TO_PICKUP)
        self.assertEqual(started["available_actions"], ["arrive-pickup", "report-exception"])
        self.assert_error_status(self.action("arrive-pickup"), 409, "gps_location_missing")

        report_rider_location(
            self.actor, latitude=ORDER_DATA["pickup_latitude"], longitude=ORDER_DATA["pickup_longitude"],
            recorded_at=timezone.now(), accuracy_meters=10,
        )
        arrived = self.action("arrive-pickup")
        self.assertEqual(arrived.status_code, 200)
        self.assertEqual(arrived.json()["delivery"]["status"], Delivery.Status.ARRIVED_AT_PICKUP)
        self.assertAlmostEqual(arrived.json()["distance_meters"], 0.0)
        self.assertEqual(self.action("arrive-pickup").json(), arrived.json())
        self.assert_error_status(self.action("start-pickup"), 409, "invalid_delivery_transition")

        pickup = self.assert_action_status("confirm-pickup", Delivery.Status.PICKED_UP)
        self.assertIsNotNone(pickup["picked_up_at"])
        self.assert_action_status("start-transit", Delivery.Status.IN_TRANSIT)
        self.assert_error_status(self.action("arrive-dropoff"), 409, "outside_dropoff_geofence")
        report_rider_location(
            self.actor, latitude=ORDER_DATA["dropoff_latitude"], longitude=ORDER_DATA["dropoff_longitude"],
            recorded_at=timezone.now(), accuracy_meters=10,
        )
        destination = self.assert_action_status("arrive-dropoff", Delivery.Status.ARRIVED_AT_DROPOFF)
        self.assertEqual(destination["available_actions"], ["complete", "report-exception"])
        self.assert_error_status(self.action("complete"), 400)

        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.status, Delivery.Status.ARRIVED_AT_DROPOFF)
        self.assertIsNone(self.delivery.delivered_at)
        self.assertEqual(self.delivery.status_history.count(), 7)
        history = self.delivery.status_history.get(new_status=Delivery.Status.ARRIVED_AT_DROPOFF)
        self.assertEqual(history.metadata["accuracy_meters"], 10)
        self.assertAlmostEqual(history.metadata["distance_meters"], 0.0)

    def test_reading_sent_with_an_action_must_be_complete_and_only_where_it_is_needed(self):
        reading = {
            "latitude": ORDER_DATA["pickup_latitude"], "longitude": ORDER_DATA["pickup_longitude"],
            "recorded_at": timezone.now().isoformat(), "accuracy_meters": 10,
        }
        self.assert_error_status(self.action("start-pickup", body=json.dumps(reading)), 400, "validation_error")
        self.assert_action_status("start-pickup", Delivery.Status.EN_ROUTE_TO_PICKUP)
        for body, fields in (
            ({"accuracy_meters": 10}, {"latitude", "longitude", "recorded_at"}),
            ({**reading, "recorded_at": "yesterday"}, {"recorded_at"}),
            ({**reading, "rider_id": self.rider.pk}, {"rider_id"}),
        ):
            with self.subTest(fields=fields):
                response = self.action("arrive-pickup", body=json.dumps(body))
                self.assert_error_status(response, 400, "validation_error")
                self.assertEqual(set(response.json()["error"]["fields"]), fields)
        self.assertEqual(self.action("arrive-pickup", body=json.dumps(reading)).status_code, 200)


@skipUnless(connection.vendor == "postgresql", "HTTP concurrency uses separate PostgreSQL connections.")
@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class RiderDeliveryHTTPConcurrencyTests(TransactionTestCase):
    def test_two_authenticated_requests_append_a_single_start_pickup_event(self):
        _, actor, _, delivery = create_assigned_delivery("concurrent-delivery-api")
        make_test_login(actor)
        token = login(new_client(), actor)
        action = rider_delivery_url("start-pickup", delivery.pk)
        barrier = Barrier(2)

        def request_on_separate_connection():
            try:
                with connections["default"].cursor() as cursor:
                    cursor.execute("SET lock_timeout = '5s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    pid = cursor.fetchone()[0]
                client = new_client()
                csrf = csrf_token(client)
                barrier.wait(timeout=5)
                response = client.post(
                    action, {}, content_type="application/json",
                    HTTP_AUTHORIZATION=f"Bearer {token}", HTTP_X_CSRFTOKEN=csrf,
                )
                return pid, response.status_code, response.json()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            calls = [executor.submit(request_on_separate_connection) for _ in range(2)]
            first, second = [call.result(timeout=12) for call in calls]

        self.assertNotEqual(first[0], second[0])
        self.assertEqual(first[1], 200)
        self.assertEqual(second[1], 200)
        self.assertEqual(first[2], second[2])
        self.assertEqual(first[2]["delivery"]["status"], Delivery.Status.EN_ROUTE_TO_PICKUP)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, Delivery.Status.EN_ROUTE_TO_PICKUP)
        event = delivery.status_history.get(new_status=Delivery.Status.EN_ROUTE_TO_PICKUP)
        self.assertEqual(event.previous_status, Delivery.Status.ASSIGNED)
        self.assertEqual(event.actor_id, actor.pk)
        self.assertEqual(delivery.status_history.count(), 3)
