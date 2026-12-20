from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import RiderProfile, User
from accounts.services import start_session
from dispatch.models import DeliveryOffer, DispatchJob, RiderReservation
from orders.models import Delivery, Order


PASSWORD = "Quiet-comet-782!development"


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class RiderOfferAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.rider = cls.create_rider("offer-rider")
        cls.other = cls.create_rider("other-offer-rider")
        cls.no_profile = cls.create_user("unprovisioned-rider", User.Role.RIDER)
        cls.customer = cls.create_user("offer-customer", User.Role.CUSTOMER)

    @staticmethod
    def create_user(username, role):
        return User.objects.create_user(
            username=username, email=f"{username}@example.test", role=role, password=PASSWORD
        )

    @classmethod
    def create_rider(cls, username):
        user = cls.create_user(username, User.Role.RIDER)
        return RiderProfile.objects.create(
            user=user, is_online=True, availability_status=RiderProfile.AvailabilityStatus.RESERVED
        )

    def setUp(self):
        self.now = timezone.now().replace(microsecond=0)
        self.client = Client(enforce_csrf_checks=True)
        self.history_url = reverse("tracking:offers")
        self.active_url = reverse("tracking:active-offer")
        self.rider_headers = self.auth_headers(self.rider.user)

    @staticmethod
    def auth_headers(user):
        _, issued = start_session(user.email, PASSWORD, "Rider offer API test")
        return {"HTTP_AUTHORIZATION": f"Bearer {issued.access_token}"}

    @staticmethod
    def detail_url(offer_id):
        return reverse("tracking:offer-detail", kwargs={"offer_id": offer_id})

    def get(self, url, *, headers=None, query=None):
        with patch("tracking.offer_views.now", return_value=self.now):
            return self.client.get(url, query or {}, **(self.rider_headers if headers is None else headers))

    def create_offer(self, *, rider=None, offset=-3, reservation_status=RiderReservation.Status.ACTIVE):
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
            deadline_at=self.now + timedelta(minutes=1),
        )
        offered_at = self.now + timedelta(seconds=offset)
        expiry = offered_at + timedelta(seconds=30)
        reservation = RiderReservation.objects.create(
            rider=rider or self.rider,
            dispatch_job=job,
            status=reservation_status,
            reserved_at=offered_at,
            expires_at=expiry,
            released_at=None if reservation_status == RiderReservation.Status.ACTIVE else self.now,
        )
        return DeliveryOffer.objects.create(
            reservation=reservation,
            pickup_distance_km=1.2,
            estimated_duration_seconds=480,
            offered_at=offered_at,
            expires_at=expiry,
        )

    def test_routes_require_a_rider_token_and_an_existing_rider_profile(self):
        forbidden = self.auth_headers(self.customer)
        no_profile = self.auth_headers(self.no_profile)
        for url in (self.history_url, self.active_url, self.detail_url(uuid4())):
            with self.subTest(url=url):
                anonymous = self.get(url, headers={})
                self.assertEqual(anonymous.status_code, 401)
                self.assertEqual(anonymous.headers["WWW-Authenticate"], "Bearer")
                self.assertEqual(self.get(url, headers=forbidden).status_code, 403)
                missing = self.get(url, headers=no_profile)
                self.assertEqual(missing.status_code, 404)
                self.assertEqual(missing.json()["error"]["code"], "resource_not_found")

        self.assertFalse(RiderProfile.objects.filter(user=self.no_profile).exists())

    def test_active_and_detail_return_only_required_data_with_server_time(self):
        empty = self.get(self.active_url)
        self.assertEqual(empty.status_code, 200)
        self.assertEqual(empty.json(), {"offer": None})
        offer = self.create_offer()

        active = self.get(self.active_url)
        self.assertEqual(active.status_code, 200)
        self.assertIn("no-store", active.headers["Cache-Control"])
        result = active.json()["offer"]
        self.assertEqual(set(result), {
            "id", "delivery_id", "order_id", "pickup", "dropoff", "delivery_status", "status", "pickup_distance_km",
            "estimated_duration_seconds", "offered_at", "expires_at", "remaining_seconds",
        })
        order = offer.reservation.dispatch_job.delivery.order
        self.assertEqual(result["pickup"], {
            "address": order.pickup_address, "latitude": f"{float(order.pickup_latitude):.6f}",
            "longitude": f"{float(order.pickup_longitude):.6f}",
        })
        self.assertEqual(result["id"], str(offer.pk))
        self.assertEqual(result["delivery_id"], offer.reservation.dispatch_job.delivery_id)
        self.assertEqual(result["delivery_status"], Delivery.Status.PLACED)
        self.assertEqual(result["status"], DeliveryOffer.Status.PENDING)
        self.assertEqual(result["pickup_distance_km"], 1.2)
        self.assertEqual(result["estimated_duration_seconds"], 480)
        self.assertEqual(result["remaining_seconds"], 27)
        detail = self.get(self.detail_url(offer.pk))
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json(), active.json())

    def test_addresses_disappear_once_the_offer_is_gone(self):
        offer = self.create_offer()
        DeliveryOffer.objects.filter(pk=offer.pk).update(status=DeliveryOffer.Status.REJECTED, responded_at=self.now)
        result = self.get(self.detail_url(offer.pk)).json()["offer"]
        self.assertEqual((result["status"], result["pickup"], result["dropoff"]), ("REJECTED", None, None))

    def test_rider_cannot_read_other_riders_offers_or_select_rider_with_query_parameter(self):
        other_offer = self.create_offer(rider=self.other)
        detail = self.get(self.detail_url(other_offer.pk), query={"rider_id": self.other.pk})
        self.assertEqual(detail.status_code, 404)
        self.assertEqual(detail.json(), self.get(self.detail_url(uuid4())).json())
        self.assertEqual(self.get(self.active_url, query={"rider_id": self.other.pk}).json(), {"offer": None})
        self.assertEqual(self.get(self.history_url, query={"rider_id": self.other.pk}).json()["results"], [])

    def test_history_is_paginated_with_stored_status_and_newest_offers_first(self):
        previous = self.create_offer(offset=-45, reservation_status=RiderReservation.Status.RELEASED)
        current = self.create_offer()
        self.create_offer(rider=self.other)

        first = self.get(self.history_url, query={"page_size": 1})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["count"], 2)
        self.assertEqual(first.json()["page"], 1)
        self.assertEqual(first.json()["page_size"], 1)
        self.assertEqual(first.json()["results"][0]["id"], str(current.pk))
        second = self.get(self.history_url, query={"page_size": 1, "page": 2})
        self.assertEqual(second.status_code, 200)
        entry = second.json()["results"][0]
        self.assertEqual(entry["id"], str(previous.pk))
        self.assertEqual(entry["status"], DeliveryOffer.Status.PENDING)
        self.assertEqual(entry["remaining_seconds"], 0)
        self.assertEqual(self.get(self.history_url, query={"page_size": 101}).status_code, 400)

    def test_offer_and_reservation_expire_at_the_exact_deadline(self):
        offer = self.create_offer()
        reservation = offer.reservation
        for model, item in ((DeliveryOffer, offer), (RiderReservation, reservation)):
            with self.subTest(model=model):
                model.objects.filter(pk=item.pk).update(expires_at=self.now)
                self.assertEqual(self.get(self.active_url).json(), {"offer": None})
                detail = self.get(self.detail_url(offer.pk)).json()["offer"]
                self.assertEqual(detail["status"], DeliveryOffer.Status.PENDING)
                self.assertEqual(detail["remaining_seconds"], 0)
                item.refresh_from_db()
                self.assertEqual(item.expires_at, self.now)
                model.objects.filter(pk=item.pk).update(expires_at=self.now + timedelta(seconds=27))

        offer.refresh_from_db()
        reservation.refresh_from_db()
        self.rider.refresh_from_db()
        reservation.dispatch_job.refresh_from_db()
        self.assertEqual(offer.status, DeliveryOffer.Status.PENDING)
        self.assertEqual(reservation.status, RiderReservation.Status.ACTIVE)
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.RESERVED)
        self.assertEqual(reservation.dispatch_job.status, DispatchJob.Status.WAITING_FOR_RESPONSE)

    def test_active_offer_uses_earlier_reservation_deadline(self):
        offer = self.create_offer()
        RiderReservation.objects.filter(pk=offer.reservation_id).update(
            expires_at=self.now + timedelta(milliseconds=400)
        )
        self.assertEqual(self.get(self.active_url).json()["offer"]["remaining_seconds"], 1)

    def test_active_offer_excludes_invalid_related_states(self):
        offer = self.create_offer()
        reservation = offer.reservation
        job = reservation.dispatch_job
        delivery = job.delivery
        for model, row, field_changes, restore in (
            (DeliveryOffer, offer, {"status": DeliveryOffer.Status.CANCELLED}, {"status": offer.status}),
            (RiderReservation, reservation,
             {"status": RiderReservation.Status.RELEASED, "released_at": self.now},
             {"status": reservation.status, "released_at": None}),
            (DispatchJob, job, {"status": DispatchJob.Status.CANDIDATE_READY}, {"status": job.status}),
            (Delivery, delivery,
             {"status": Delivery.Status.CANCELLED, "cancelled_at": self.now},
             {"status": delivery.status, "cancelled_at": None}),
            (Delivery, delivery, {"assigned_rider_id": self.other.pk}, {"assigned_rider_id": None}),
            (Delivery, delivery, {"assigned_at": self.now}, {"assigned_at": None}),
        ):
            with self.subTest(field_changes=field_changes):
                model.objects.filter(pk=row.pk).update(**field_changes)
                self.assertEqual(self.get(self.active_url).json(), {"offer": None})
                self.assertEqual(self.get(self.detail_url(offer.pk)).json()["offer"]["remaining_seconds"], 0)
                model.objects.filter(pk=row.pk).update(**restore)


class RiderDashboardTests(SimpleTestCase):
    @override_settings(TRACKPULSE_RIDER_OFFER_POLL_SECONDS=5)
    def test_dashboard_shell_uses_configured_polling_interval(self):
        response = self.client.get(reverse("rider-dashboard"))

        self.assertTemplateUsed(response, "tracking/rider_dashboard.html")
        self.assertContains(response, 'data-poll-interval-ms="5000"')
        self.assertContains(response, f'data-offer-url="{reverse("tracking:active-offer")}"')
        self.assertIn("no-store", response.headers["Cache-Control"])
