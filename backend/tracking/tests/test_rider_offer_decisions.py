from datetime import timedelta
import json
from uuid import uuid4

from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import RiderProfile, User
from accounts.services import start_session
from core.api import MAX_JSON_BYTES
from dispatch.models import DeliveryOffer, DispatchJob, RiderReservation
from orders.models import Delivery, Order
from tracking.models import LatestRiderLocation


PASSWORD = "Quiet-comet-782!development"


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class RiderOfferDecisionAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.rider = cls.create_rider("decision-rider")
        cls.other = cls.create_rider("other-decision-rider")
        cls.customer = cls.create_user("decision-customer", User.Role.CUSTOMER)
        cls.unprovisioned = cls.create_user("unprovisioned-decision-rider", User.Role.RIDER)

    @staticmethod
    def create_user(username, role):
        return User.objects.create_user(
            username=username, email=f"{username}@example.test", role=role, password=PASSWORD
        )

    @classmethod
    def create_rider(cls, username):
        return RiderProfile.objects.create(
            user=cls.create_user(username, User.Role.RIDER),
            is_online=True,
            availability_status=RiderProfile.AvailabilityStatus.RESERVED,
        )

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.csrf_token = self.client.get(reverse("accounts:csrf")).json()["csrf_token"]
        self.rider_headers = self.auth_headers(self.rider.user)

    @staticmethod
    def auth_headers(user):
        _, issued = start_session(user.email, PASSWORD, "Rider offer decision API test")
        return {"HTTP_AUTHORIZATION": f"Bearer {issued.access_token}"}

    def create_offer(self, *, expired=False):
        checked_at = timezone.now()
        LatestRiderLocation.objects.create(
            rider=self.rider, latitude="32.187700", longitude="74.194500", recorded_at=checked_at,
        )
        offered_at = checked_at - timedelta(seconds=30 if expired else 5)
        expires_at = offered_at + timedelta(seconds=30)
        order = Order.objects.create(
            customer=self.customer,
            pickup_address="Demo pickup",
            pickup_latitude="32.187700",
            pickup_longitude="74.194500",
            dropoff_address="Demo drop-off",
            dropoff_latitude="32.191000",
            dropoff_longitude="74.198000",
        )
        delivery = Delivery.objects.create(order=order)
        job = DispatchJob.objects.create(
            delivery=delivery,
            status=DispatchJob.Status.WAITING_FOR_RESPONSE,
            attempt_count=1,
            deadline_at=checked_at + timedelta(minutes=2),
        )
        reservation = RiderReservation.objects.create(
            rider=self.rider,
            dispatch_job=job,
            reserved_at=offered_at,
            expires_at=expires_at,
        )
        return DeliveryOffer.objects.create(
            reservation=reservation,
            pickup_distance_km=1.2,
            estimated_duration_seconds=480,
            offered_at=offered_at,
            expires_at=expires_at,
        )

    def respond(self, action, offer_id, *, body=b"", content_type="application/json", headers=None, csrf=True):
        url = reverse(f"tracking:{action}-offer", kwargs={"offer_id": offer_id})
        headers = dict(self.rider_headers if headers is None else headers)
        if csrf:
            headers["HTTP_X_CSRFTOKEN"] = self.csrf_token
        return self.client.generic("POST", url, data=body, content_type=content_type, **headers)

    def test_offer_decisions_require_token_role_profile_and_ownership(self):
        offer = self.create_offer()
        customer = self.auth_headers(self.customer)
        other = self.auth_headers(self.other.user)
        unprovisioned = self.auth_headers(self.unprovisioned)
        for action in ("accept", "reject"):
            with self.subTest(action=action):
                anonymous = self.respond(action, offer.pk, headers={})
                self.assertEqual(anonymous.status_code, 401)
                self.assertEqual(anonymous.headers["WWW-Authenticate"], "Bearer")
                self.assertEqual(self.respond(action, offer.pk, headers=customer).status_code, 403)
                missing = self.respond(action, uuid4())
                self.assertEqual(missing.status_code, 404)
                for headers in (other, unprovisioned):
                    denied = self.respond(action, offer.pk, headers=headers)
                    self.assertEqual(denied.status_code, 404)
                    self.assertEqual(denied.json(), missing.json())

        offer.refresh_from_db()
        self.assertEqual(offer.status, DeliveryOffer.Status.PENDING)

    def test_offer_decisions_require_csrf(self):
        offer = self.create_offer()
        for action in ("accept", "reject"):
            with self.subTest(action=action):
                response = self.respond(action, offer.pk, csrf=False)
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.json()["error"]["code"], "csrf_failed")

        offer.refresh_from_db()
        self.assertEqual(offer.status, DeliveryOffer.Status.PENDING)

    def test_accept_is_repeatable_and_returns_the_confirmed_delivery(self):
        offer = self.create_offer()

        accepted = self.respond("accept", offer.pk, content_type="")
        self.assertEqual(accepted.status_code, 200)
        result = accepted.json()
        detail = result["offer"]
        self.assertEqual(detail["status"], DeliveryOffer.Status.ACCEPTED)
        self.assertEqual(detail["remaining_seconds"], 0)
        delivery = result["delivery"]
        self.assertEqual(set(delivery), {"id", "status", "assigned_rider_id", "assigned_at"})
        self.assertEqual(delivery["id"], offer.reservation.dispatch_job.delivery_id)
        self.assertEqual(delivery["status"], Delivery.Status.ASSIGNED)
        self.assertEqual(delivery["assigned_rider_id"], self.rider.pk)
        self.assertTrue(delivery["assigned_at"])

        repeated = self.respond("accept", offer.pk, body=b"{}")
        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(repeated.json(), result)
        self.assertEqual(self.respond("reject", offer.pk).status_code, 409)

    def test_reject_trims_reason_and_returns_the_offer(self):
        offer = self.create_offer()
        response = self.respond("reject", offer.pk, body=b'{"reason":"  Pickup too far.  "}')

        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(set(result), {"offer"})
        self.assertEqual(result["offer"]["status"], DeliveryOffer.Status.REJECTED)
        self.assertEqual(result["offer"]["delivery_status"], Delivery.Status.PLACED)
        self.assertEqual(result["offer"]["remaining_seconds"], 0)
        offer.refresh_from_db()
        self.assertEqual(offer.rejection_reason, "Pickup too far.")
        self.assertEqual(self.respond("accept", offer.pk).status_code, 409)

    def test_reject_without_a_reason(self):
        offer = self.create_offer()
        self.assertEqual(self.respond("reject", offer.pk).status_code, 200)
        offer.refresh_from_db()
        self.assertEqual(offer.rejection_reason, "")

    def test_expired_offer_cannot_be_accepted_or_rejected_before_worker_cleanup(self):
        offer = self.create_offer(expired=True)
        for action in ("accept", "reject"):
            with self.subTest(action=action):
                conflict = self.respond(action, offer.pk)
                self.assertEqual(conflict.status_code, 409)
                self.assertEqual(conflict.json()["error"]["code"], "offer_expired")
        offer.refresh_from_db()
        self.assertEqual(offer.status, DeliveryOffer.Status.PENDING)
        self.assertIsNone(offer.reservation.dispatch_job.delivery.assigned_rider_id)

    def test_payload_validation_rejects_ids_wrong_types_and_oversize_bodies(self):
        offer = self.create_offer()
        for action, body, content_type, expected in (
            ("accept", b'{"rider_id": 12}', "application/json", 400),
            ("accept", b'{"reason":"extra"}', "application/json", 400),
            ("reject", b'{"delivery_id":12}', "application/json", 400),
            ("reject", b'{"reason":12}', "application/json", 400),
            ("reject", b'{"reason":null}', "application/json", 400),
            ("reject", b'{"reason":"' + b"x" * 256 + b'"}', "application/json", 400),
            ("reject", b'{', "application/json", 400),
            ("reject", b"{}", "text/plain", 415),
            ("accept", b"x" * (MAX_JSON_BYTES + 1), "application/json", 413),
        ):
            with self.subTest(action=action, content_type=content_type, expected=expected):
                response = self.respond(action, offer.pk, body=body, content_type=content_type)
                self.assertEqual(response.status_code, expected)

        offer.refresh_from_db()
        self.assertEqual(offer.status, DeliveryOffer.Status.PENDING)


class RiderOfferDecisionSchemaTests(SimpleTestCase):
    def test_swagger_requires_bearer_and_csrf_for_both_actions(self):
        response = self.client.get(reverse("core:openapi-schema"))
        try:
            schema = json.loads(b"".join(response.streaming_content))
        finally:
            response.close()
        for action in ("accept", "reject"):
            with self.subTest(action=action):
                operation = schema["paths"][f"/api/riders/offers/{{offer_id}}/{action}/"]["post"]
                self.assertEqual(operation["security"], [{"bearerAuth": [], "csrfToken": []}])
                self.assertFalse(operation["requestBody"]["required"])
                self.assertEqual(set(operation["responses"]), {"200", "400", "401", "403", "404", "409", "413", "415"})
