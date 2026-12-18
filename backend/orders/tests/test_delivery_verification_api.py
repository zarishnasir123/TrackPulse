from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import UUID

from django.db import connection, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import RiderProfile, User
from accounts.tests.test_jwt import PASSWORD, csrf_token, get_api, new_client, post_json
from dispatch.models import DispatchJob
from dispatch.services import set_job_state
from orders.delivery_transitions import transition_delivery
from orders.models import Delivery, DeliveryStatusHistory, DeliveryVerification
from orders.services import create_order
from orders.tests.test_delivery_transitions import create_assigned_delivery
from orders.tests.test_orders import ORDER_DATA
from tracking.models import LatestRiderLocation


POD_TEST_SETTINGS = {
    "TRACKPULSE_POD_SECRET": "Synthetic proof of delivery test-only secret",
    "TRACKPULSE_POD_MAX_ATTEMPTS": 5,
    "TRACKPULSE_POD_GENERATION_LIMIT": 3,
    "TRACKPULSE_POD_EXPIRY_SECONDS": 300,
    "TRACKPULSE_POD_RATE_WINDOW_SECONDS": 900,
    "TRACKPULSE_GEOFENCE_RADIUS_METERS": 100,
    "TRACKPULSE_GEOFENCE_MAX_AGE_SECONDS": 30,
    "TRACKPULSE_GEOFENCE_MAX_ACCURACY_METERS": 50,
    "PASSWORD_HASHERS": ["django.contrib.auth.hashers.MD5PasswordHasher"],
}


def provision_test_login(user):
    user.email = f"{user.username}@example.test"
    user.set_password(PASSWORD)
    user.save(update_fields=("email", "password"))
    return user


def sign_in(client, user):
    response = post_json(client, reverse("accounts:login"), {"email": user.email, "password": PASSWORD})
    if response.status_code != 200:
        raise AssertionError(f"Fixture login returned HTTP {response.status_code}.")
    return response.json()["access_token"]


def make_dropoff_delivery(prefix):
    customer, actor, rider, delivery = create_assigned_delivery(prefix)
    set_job_state(delivery.dispatch_jobs.get(), DispatchJob.Status.ASSIGNED)
    for status in (
        Delivery.Status.EN_ROUTE_TO_PICKUP, Delivery.Status.ARRIVED_AT_PICKUP, Delivery.Status.PICKED_UP,
        Delivery.Status.IN_TRANSIT, Delivery.Status.ARRIVED_AT_DROPOFF,
    ):
        delivery = transition_delivery(delivery.pk, status, actor=actor)
    provision_test_login(customer)
    provision_test_login(actor)
    return customer, actor, rider, delivery


def fresh_dropoff_gps(delivery, rider, **changes):
    now = timezone.now()
    defaults = {
        "latitude": delivery.order.dropoff_latitude,
        "longitude": delivery.order.dropoff_longitude,
        "recorded_at": now - timedelta(seconds=1),
        "received_at": now,
        "accuracy_meters": 12,
    }
    defaults.update(changes)
    latest, _ = LatestRiderLocation.objects.update_or_create(rider=rider, defaults=defaults)
    return latest


def verification_url(delivery_id):
    return reverse("customer-deliveries:generate-verification", kwargs={"delivery_id": delivery_id})


def completion_url(delivery_id):
    return reverse("rider-deliveries:complete", kwargs={"delivery_id": delivery_id})


@override_settings(**POD_TEST_SETTINGS)
class ProofOfDeliveryAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer, cls.actor, cls.rider, cls.delivery = make_dropoff_delivery("proof-of-delivery")
        cls.other_customer = provision_test_login(User.objects.create_user(username="unrelated-proof-customer"))
        cls.other_rider = provision_test_login(
            User.objects.create_user(username="unrelated-proof-rider", role=User.Role.RIDER),
        )

    def setUp(self):
        self.rider_client = new_client()
        self.customer_client = new_client()
        self.rider_token = sign_in(self.rider_client, self.actor)
        self.customer_token = sign_in(self.customer_client, self.customer)
        self.gps = fresh_dropoff_gps(self.delivery, self.rider)

    def generate(self):
        return post_json(self.customer_client, verification_url(self.delivery.pk), {}, self.customer_token)

    def complete(self, code):
        return post_json(self.rider_client, completion_url(self.delivery.pk), {"otp": code}, self.rider_token)

    def issue(self):
        response = self.generate()
        self.assertEqual(response.status_code, 201)
        return response.json()["verification"]

    def assert_error(self, response, status, code):
        self.assertEqual(response.status_code, status)
        self.assertEqual(response.json()["error"]["code"], code)

    def assert_at_dropoff(self):
        self.delivery.refresh_from_db()
        self.rider.refresh_from_db()
        self.assertEqual(self.delivery.status, Delivery.Status.ARRIVED_AT_DROPOFF)
        self.assertIsNone(self.delivery.delivered_at)
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.BUSY)
        self.assertFalse(self.delivery.status_history.filter(new_status=Delivery.Status.DELIVERED).exists())

    def test_generation_requires_authenticated_order_owner_and_eligible_stage(self):
        target = verification_url(self.delivery.pk)
        self.assertEqual(target, f"/api/customer/deliveries/{self.delivery.pk}/verification/generate/")
        self.assertEqual(completion_url(self.delivery.pk), f"/api/rider/deliveries/{self.delivery.pk}/complete/")
        self.assert_error(post_json(self.customer_client, target, {}), 401, "authentication_required")
        self.assert_error(post_json(self.rider_client, target, {}, self.rider_token), 403, "permission_denied")
        other = new_client()
        foreign = sign_in(other, self.other_customer)
        self.assert_error(post_json(other, target, {}, foreign), 404, "resource_not_found")
        unready = create_order(self.customer, ORDER_DATA).delivery
        self.assert_error(
            post_json(self.customer_client, verification_url(unready.pk), {}, self.customer_token),
            409, "invalid_delivery_transition",
        )
        self.assertFalse(DeliveryVerification.objects.exists())
        self.assert_at_dropoff()

    def test_generation_returns_a_padded_otp_but_stores_only_its_context_bound_digest(self):
        with patch("orders.delivery_verification.secrets.randbelow", side_effect=[7, 7, 8]):
            response = self.generate()
            self.assertEqual(response.status_code, 201)
            self.assertIn("no-store", response.headers["Cache-Control"])
            issued = response.json()["verification"]
            self.assertEqual(set(issued), {"id", "otp", "expires_at", "max_attempts"})
            self.assertEqual(issued["otp"], "000007")
            self.assertEqual(issued["max_attempts"], 5)
            first = DeliveryVerification.objects.get(pk=UUID(issued["id"]))
            self.assertEqual(first.status, DeliveryVerification.Status.PENDING)
            self.assertRegex(first.code_digest, r"^[0-9a-f]{64}$")
            self.assertNotEqual(first.code_digest, issued["otp"])
            self.assertEqual(first.expires_at - first.created_at, timedelta(seconds=300))
            self.assertEqual(first.failed_attempts, 0)
            self.assertIsNone(first.last_failed_at)

            second = self.issue()
            self.assertEqual(second["otp"], "000008")
        first.refresh_from_db()
        self.assertEqual(first.status, DeliveryVerification.Status.REVOKED)
        self.assertEqual(self.delivery.verifications.get(status=DeliveryVerification.Status.PENDING).pk, UUID(second["id"]))

    def test_verification_digest_cannot_be_copied_between_deliveries(self):
        first = self.issue()
        other_customer, other_actor, other_rider, other_delivery = make_dropoff_delivery("isolated-proof")
        fresh_dropoff_gps(other_delivery, other_rider)
        row = DeliveryVerification.objects.get(pk=first["id"])
        DeliveryVerification.objects.create(
            delivery=other_delivery, code_digest=row.code_digest, expires_at=row.expires_at, max_attempts=5,
        )
        client = new_client()
        token = sign_in(client, other_actor)

        response = post_json(client, completion_url(other_delivery.pk), {"otp": first["otp"]}, token)
        self.assert_error(response, 409, "invalid_otp")
        other_delivery.refresh_from_db()
        self.assertEqual(other_delivery.status, Delivery.Status.ARRIVED_AT_DROPOFF)
        self.assertEqual(other_delivery.order.customer_id, other_customer.pk)

    def test_only_assigned_rider_can_complete_and_gps_rejections_do_not_use_attempts(self):
        issued = self.issue()
        url = completion_url(self.delivery.pk)
        data = {"otp": issued["otp"]}
        self.assert_error(post_json(self.rider_client, url, data), 401, "authentication_required")
        self.assert_error(post_json(self.customer_client, url, data, self.customer_token), 403, "permission_denied")
        foreign = new_client()
        foreign_token = sign_in(foreign, self.other_rider)
        self.assert_error(post_json(foreign, url, data, foreign_token), 404, "resource_not_found")

        LatestRiderLocation.objects.filter(rider=self.rider).delete()
        self.assert_error(self.complete(issued["otp"]), 409, "gps_location_missing")
        old = timezone.now() - timedelta(seconds=35)
        fresh_dropoff_gps(self.delivery, self.rider, recorded_at=old, received_at=old)
        self.assert_error(self.complete(issued["otp"]), 409, "gps_location_stale")
        fresh_dropoff_gps(
            self.delivery, self.rider,
            latitude=self.delivery.order.pickup_latitude, longitude=self.delivery.order.pickup_longitude,
        )
        self.assert_error(self.complete(issued["otp"]), 409, "outside_dropoff_geofence")

        row = DeliveryVerification.objects.get(pk=issued["id"])
        self.assertEqual(row.status, DeliveryVerification.Status.PENDING)
        self.assertEqual(row.failed_attempts, 0)
        self.assertIsNone(row.last_failed_at)
        self.assert_at_dropoff()

    def test_blank_malformed_numeric_and_non_ascii_codes_cannot_consume_an_attempt(self):
        issued = self.issue()
        url = completion_url(self.delivery.pk)
        csrf_failure = self.rider_client.post(
            url, {"otp": issued["otp"]}, content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.rider_token}",
        )
        self.assert_error(csrf_failure, 403, "csrf_failed")
        for body in ({}, {"otp": 123456}, {"otp": "12345"}, {"otp": "１２３４５６"}, {"otp": "123456\n"}):
            with self.subTest(body=body):
                response = post_json(self.rider_client, url, body, self.rider_token)
                self.assert_error(response, 400, "validation_error")

        row = DeliveryVerification.objects.get(pk=issued["id"])
        self.assertEqual(row.failed_attempts, 0)
        self.assert_at_dropoff()

    def test_missing_proof_secret_fails_closed(self):
        with self.settings(TRACKPULSE_POD_SECRET=""):
            self.assert_error(self.generate(), 503, "verification_unavailable")
        self.assertFalse(self.delivery.verifications.exists())

        issued = self.issue()
        with self.settings(TRACKPULSE_POD_SECRET=""):
            self.assert_error(self.complete(issued["otp"]), 503, "verification_unavailable")
        verification = self.delivery.verifications.get(pk=issued["id"])
        self.assertEqual(verification.status, DeliveryVerification.Status.PENDING)
        self.assertEqual(verification.failed_attempts, 0)
        self.assert_at_dropoff()

    def test_missing_and_expired_verification_do_not_complete_delivery(self):
        self.assert_error(self.complete("000001"), 409, "verification_missing")
        issued = self.issue()
        now = timezone.now()
        DeliveryVerification.objects.filter(pk=issued["id"]).update(
            created_at=now - timedelta(seconds=301), expires_at=now - timedelta(seconds=1),
        )

        self.assert_error(self.complete(issued["otp"]), 409, "verification_expired")
        self.assert_error(self.complete(issued["otp"]), 409, "verification_expired")
        row = DeliveryVerification.objects.get(pk=issued["id"])
        self.assertEqual(row.status, DeliveryVerification.Status.EXPIRED)
        self.assertEqual(row.failed_attempts, 0)
        self.assert_at_dropoff()

    def test_wrong_code_attempts_persist_and_regeneration_cannot_reset_the_budget(self):
        with self.settings(TRACKPULSE_POD_MAX_ATTEMPTS=2):
            with patch("orders.delivery_verification.secrets.randbelow", side_effect=[100001, 100002]):
                first = self.issue()
                wrong = self.complete("000000")
                self.assert_error(wrong, 409, "invalid_otp")
                self.assertEqual(wrong.json()["error"]["fields"]["remaining_attempts"], ["1"])
                drained = DeliveryVerification.objects.get(pk=first["id"])
                self.assertEqual(drained.failed_attempts, 1)
                self.assertIsNotNone(drained.last_failed_at)

                second = self.issue()

            drained.refresh_from_db()
            self.assertEqual(drained.status, DeliveryVerification.Status.REVOKED)
            self.assert_error(self.complete(first["otp"]), 429, "verification_attempt_limit")
            self.assert_error(self.complete(second["otp"]), 429, "verification_attempt_limit")
            self.assert_error(self.generate(), 429, "verification_attempt_limit")
            locked = DeliveryVerification.objects.get(pk=second["id"])
            self.assertEqual(locked.status, DeliveryVerification.Status.LOCKED)
            self.assertEqual(locked.failed_attempts, 1)
            self.assertIsNotNone(locked.last_failed_at)
            self.assert_at_dropoff()

            cooldown = timezone.now() - timedelta(seconds=901)
            self.delivery.verifications.update(last_failed_at=cooldown)
            regenerated = self.issue()
            self.assertEqual(self.complete(regenerated["otp"]).status_code, 200)

    def test_generation_limit_does_not_revoke_current_code_and_resets_after_window(self):
        with self.settings(TRACKPULSE_POD_GENERATION_LIMIT=2):
            self.issue()
            current = self.issue()
            self.assert_error(self.generate(), 429, "verification_generation_limit")
            row = DeliveryVerification.objects.get(pk=current["id"])
            self.assertEqual(row.status, DeliveryVerification.Status.PENDING)
            self.assertEqual(self.delivery.verifications.count(), 2)

            backdate = timezone.now() - timedelta(seconds=901)
            self.delivery.verifications.update(
                created_at=backdate, expires_at=backdate + timedelta(seconds=300),
            )
            renewed = self.issue()

        row.refresh_from_db()
        self.assertEqual(row.status, DeliveryVerification.Status.EXPIRED)
        self.assertEqual(self.delivery.verifications.get(status=DeliveryVerification.Status.PENDING).pk, UUID(renewed["id"]))

    def test_success_consumes_code_once_records_gps_history_and_releases_rider(self):
        issued = self.issue()
        finished = self.complete(issued["otp"])

        self.assertEqual(finished.status_code, 200)
        self.assertEqual(set(finished.json()), {"delivery"})
        self.assertEqual(finished.json()["delivery"]["status"], Delivery.Status.DELIVERED)
        self.assertNotIn("otp", finished.json()["delivery"])
        self.assert_error(self.complete(issued["otp"]), 409, "verification_consumed")

        row = DeliveryVerification.objects.get(pk=issued["id"])
        self.delivery.refresh_from_db()
        self.rider.refresh_from_db()
        self.assertEqual(row.status, DeliveryVerification.Status.VERIFIED)
        self.assertEqual(row.verified_by_id, self.actor.pk)
        self.assertEqual(row.verified_at, self.delivery.delivered_at)
        self.assertEqual(self.delivery.status, Delivery.Status.DELIVERED)
        self.assertEqual(self.delivery.dispatch_jobs.get().status, DispatchJob.Status.ASSIGNED)
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.AVAILABLE)
        event = self.delivery.status_history.get(new_status=Delivery.Status.DELIVERED)
        self.assertEqual(event.previous_status, Delivery.Status.ARRIVED_AT_DROPOFF)
        self.assertEqual(event.actor_id, self.actor.pk)
        self.assertEqual(event.source, DeliveryStatusHistory.Source.RIDER)
        self.assertAlmostEqual(event.latitude, float(self.gps.latitude))
        self.assertAlmostEqual(event.longitude, float(self.gps.longitude))
        self.assertEqual(event.created_at, row.verified_at)
        self.assertEqual(event.metadata["verification_id"], issued["id"])
        self.assertEqual(event.metadata["distance_meters"], 0)
        self.assertEqual(event.metadata["accuracy_meters"], 12)
        public_path = reverse("rider-deliveries:history", kwargs={"delivery_id": self.delivery.pk})
        history = get_api(self.rider_client, public_path, self.rider_token).json()["results"]
        self.assertTrue(all(not ({"otp", "code_digest", "metadata"} & event.keys()) for event in history))

    def test_history_error_rolls_back_proof_consumption_and_delivery(self):
        issued = self.issue()
        with patch.object(
            DeliveryStatusHistory, "save", autospec=True, side_effect=RuntimeError("Synthetic proof history failure"),
        ) as save:
            with self.assertRaisesMessage(RuntimeError, "Synthetic proof history failure"):
                self.complete(issued["otp"])

        save.assert_called_once()
        row = DeliveryVerification.objects.get(pk=issued["id"])
        self.assertEqual(row.status, DeliveryVerification.Status.PENDING)
        self.assertIsNone(row.verified_at)
        self.assertIsNone(row.verified_by_id)
        self.assert_at_dropoff()
        self.assertEqual(self.complete(issued["otp"]).status_code, 200)


@skipUnless(connection.vendor == "postgresql", "Proof concurrency uses separate PostgreSQL connections.")
@override_settings(**POD_TEST_SETTINGS)
class ProofOfDeliveryConcurrencyTests(TransactionTestCase):
    def setUp(self):
        customer, actor, rider, self.delivery = make_dropoff_delivery("concurrent-proof")
        fresh_dropoff_gps(self.delivery, rider)
        self.customer_token = sign_in(new_client(), customer)
        self.rider_token = sign_in(new_client(), actor)

    def simultaneous_posts(self, url, payload, token):
        barrier = Barrier(2)

        def post_on_separate_connection():
            try:
                with connections["default"].cursor() as cursor:
                    cursor.execute("SET lock_timeout = '5s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    pid = cursor.fetchone()[0]
                client = new_client()
                csrf = csrf_token(client)
                barrier.wait(timeout=5)
                response = client.post(
                    url, payload, content_type="application/json",
                    HTTP_AUTHORIZATION=f"Bearer {token}", HTTP_X_CSRFTOKEN=csrf,
                )
                return pid, response.status_code, response.json()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            calls = [executor.submit(post_on_separate_connection) for _ in range(2)]
            first, second = [call.result(timeout=12) for call in calls]
        self.assertNotEqual(first[0], second[0])
        return first[1:], second[1:]

    def test_concurrent_completion_consumes_code_once_and_creates_a_single_history_event(self):
        code = post_json(new_client(), verification_url(self.delivery.pk), {}, self.customer_token)
        self.assertEqual(code.status_code, 201)
        issued = code.json()["verification"]

        outcomes = self.simultaneous_posts(
            completion_url(self.delivery.pk), {"otp": issued["otp"]}, self.rider_token,
        )

        self.assertCountEqual([status for status, _ in outcomes], [200, 409])
        denied = next(payload for status, payload in outcomes if status == 409)
        self.assertEqual(denied["error"]["code"], "verification_consumed")
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.status, Delivery.Status.DELIVERED)
        self.assertEqual(self.delivery.verifications.get().status, DeliveryVerification.Status.VERIFIED)
        self.assertEqual(self.delivery.status_history.filter(new_status=Delivery.Status.DELIVERED).count(), 1)

    def test_concurrent_generation_leaves_exactly_one_pending_code(self):
        url = verification_url(self.delivery.pk)
        with patch("orders.delivery_verification.secrets.randbelow", side_effect=[200001, 200002]):
            outcomes = self.simultaneous_posts(url, {}, self.customer_token)

        self.assertEqual([status for status, _ in outcomes], [201, 201])
        ids = {UUID(payload["verification"]["id"]) for _, payload in outcomes}
        verifications = self.delivery.verifications.all()
        self.assertEqual(set(verifications.values_list("pk", flat=True)), ids)
        self.assertCountEqual(verifications.values_list("status", flat=True), [
            DeliveryVerification.Status.PENDING, DeliveryVerification.Status.REVOKED,
        ])
