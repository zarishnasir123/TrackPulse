from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.utils import timezone

from accounts.models import RiderProfile, User
from dispatch.models import DeliveryOffer, DispatchJob, RiderReservation
from orders.models import Delivery, Order


class DispatchReservationModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.now = timezone.now().replace(microsecond=0)
        cls.offer_time = cls.now + timedelta(seconds=2)
        cls.expiry = cls.now + timedelta(seconds=30)
        customer = User.objects.create_user(username="reservation-customer", role=User.Role.CUSTOMER)
        cls.rider = cls.create_rider("reservation-rider")
        cls.other_rider = cls.create_rider("reservation-other-rider")
        cls.job = cls.create_job(customer)
        cls.other_job = cls.create_job(customer)

    @staticmethod
    def create_rider(username):
        user = User.objects.create_user(username=username, role=User.Role.RIDER)
        return RiderProfile.objects.create(
            user=user, is_online=True, vehicle_type=RiderProfile.VehicleType.MOTORCYCLE
        )

    @classmethod
    def create_job(cls, customer):
        order = Order.objects.create(
            customer=customer,
            pickup_address="Demo Gujranwala pickup",
            pickup_latitude=Decimal("32.187700"),
            pickup_longitude=Decimal("74.194500"),
            dropoff_address="Demo Gujranwala drop-off",
            dropoff_latitude=Decimal("32.191000"),
            dropoff_longitude=Decimal("74.198000"),
        )
        delivery = Delivery.objects.create(order=order, status=Delivery.Status.PLACED)
        return DispatchJob.objects.create(
            delivery=delivery,
            status=DispatchJob.Status.CANDIDATE_READY,
            deadline_at=cls.now + timedelta(seconds=120),
        )

    def reservation(self, **overrides):
        data = {
            "rider": self.rider,
            "dispatch_job": self.job,
            "status": RiderReservation.Status.ACTIVE,
            "reserved_at": self.now,
            "expires_at": self.expiry,
        }
        data.update(overrides)
        return RiderReservation(**data)

    def offer(self, reservation, **overrides):
        data = {
            "reservation": reservation,
            "status": DeliveryOffer.Status.PENDING,
            "pickup_distance_km": 2.75,
            "estimated_duration_seconds": 480,
            "offered_at": self.offer_time,
            "expires_at": self.expiry,
        }
        data.update(overrides)
        return DeliveryOffer(**data)

    def assert_rejected_by_model_and_database(self, instance):
        with self.assertRaises(ValidationError):
            instance.full_clean()
        with self.assertRaises(IntegrityError), transaction.atomic():
            type(instance).objects.bulk_create([instance])

    def test_active_reservation_is_unique_per_rider(self):
        self.reservation().save()
        self.assert_rejected_by_model_and_database(self.reservation(dispatch_job=self.other_job))

    def test_active_reservation_is_unique_per_dispatch_job(self):
        self.reservation().save()
        self.assert_rejected_by_model_and_database(self.reservation(rider=self.other_rider))

    def test_active_reservations_on_distinct_riders_and_jobs_are_allowed(self):
        first = self.reservation()
        second = self.reservation(rider=self.other_rider, dispatch_job=self.other_job)
        first.save()
        second.full_clean()
        second.save()
        self.assertNotEqual(first.pk, second.pk)

    def test_historical_reservations_can_share_rider_and_job_with_active_one(self):
        historical_states = (
            (RiderReservation.Status.CONSUMED, self.expiry - timedelta(seconds=1), ""),
            (RiderReservation.Status.RELEASED, self.now, "Rider declined"),
            (RiderReservation.Status.EXPIRED, self.expiry, "Reservation expired"),
        )
        for status, released_at, release_reason in historical_states:
            with self.subTest(status=status):
                reservation = self.reservation(status=status, released_at=released_at, release_reason=release_reason)
                reservation.full_clean()
                reservation.save()
                self.assertIsInstance(reservation.pk, UUID)
        active = self.reservation()
        active.full_clean()
        active.save()

        self.assertEqual(RiderReservation.objects.filter(rider=self.rider, dispatch_job=self.job).count(), 4)
        self.assertIsNone(active.released_at)

    def test_reservation_rejects_non_future_expiry(self):
        for expires_at in (self.now, self.now - timedelta(seconds=1)):
            with self.subTest(expires_at=expires_at):
                self.assert_rejected_by_model_and_database(self.reservation(expires_at=expires_at))

    def test_reservation_rejects_invalid_status_or_release_timestamp(self):
        preceding = self.now - timedelta(seconds=1)
        cases = (
            ("UNKNOWN", None),
            (RiderReservation.Status.ACTIVE, self.now),
            (RiderReservation.Status.CONSUMED, None),
            (RiderReservation.Status.RELEASED, None),
            (RiderReservation.Status.EXPIRED, None),
            (RiderReservation.Status.CONSUMED, preceding),
            (RiderReservation.Status.RELEASED, preceding),
            (RiderReservation.Status.EXPIRED, self.expiry - timedelta(seconds=1)),
            (RiderReservation.Status.CONSUMED, self.expiry),
        )
        for status, released_at in cases:
            with self.subTest(status=status, released_at=released_at):
                self.assert_rejected_by_model_and_database(
                    self.reservation(status=status, released_at=released_at)
                )

    def test_reservation_protects_rider_and_dispatch_job(self):
        reservation = self.reservation()
        reservation.save()
        for relation in (self.rider, self.job):
            with self.subTest(model=type(relation).__name__), self.assertRaises(ProtectedError):
                relation.delete()
        self.assertTrue(RiderReservation.objects.filter(pk=reservation.pk).exists())

    def test_offer_has_unique_and_protected_reservation(self):
        reservation = self.reservation()
        reservation.save()
        offer = self.offer(reservation)
        offer.full_clean()
        offer.save()

        self.assertIsInstance(offer.pk, UUID)
        self.assertEqual(reservation.offer.pk, offer.pk)
        self.assert_rejected_by_model_and_database(self.offer(reservation))
        with self.assertRaises(ProtectedError):
            reservation.delete()

    def test_offer_rejects_non_future_expiry(self):
        reservation = self.reservation()
        reservation.save()
        for expires_at in (self.offer_time, self.offer_time - timedelta(seconds=1)):
            with self.subTest(expires_at=expires_at):
                self.assert_rejected_by_model_and_database(self.offer(reservation, expires_at=expires_at))

    def test_offer_acceptance_and_rejection_record_valid_response_times(self):
        outcomes = (
            (DeliveryOffer.Status.ACCEPTED, RiderReservation.Status.CONSUMED, self.offer_time, ""),
            (DeliveryOffer.Status.REJECTED, RiderReservation.Status.RELEASED,
             self.expiry - timedelta(seconds=1), "Rider unavailable"),
        )
        for offer_status, reservation_status, responded_at, reason in outcomes:
            with self.subTest(status=offer_status):
                reservation = self.reservation(
                    status=reservation_status, released_at=responded_at, release_reason=reason
                )
                reservation.save()
                offer = self.offer(
                    reservation, status=offer_status, responded_at=responded_at, rejection_reason=reason
                )
                offer.full_clean()
                offer.save()
                offer.refresh_from_db()
                self.assertEqual(offer.responded_at, responded_at)

    def test_offer_acceptance_and_rejection_require_response_within_offer_window(self):
        reservation = self.reservation()
        reservation.save()
        for status in (DeliveryOffer.Status.ACCEPTED, DeliveryOffer.Status.REJECTED):
            for responded_at in (None, self.offer_time - timedelta(seconds=1), self.expiry):
                with self.subTest(status=status, responded_at=responded_at):
                    self.assert_rejected_by_model_and_database(
                        self.offer(reservation, status=status, responded_at=responded_at)
                    )

    def test_pending_and_unsuccessful_terminal_offers_have_no_response_time(self):
        outcomes = (
            (DeliveryOffer.Status.PENDING, RiderReservation.Status.ACTIVE, None, ""),
            (DeliveryOffer.Status.EXPIRED, RiderReservation.Status.EXPIRED, self.expiry, "Offer expired"),
            (DeliveryOffer.Status.CANCELLED, RiderReservation.Status.RELEASED, self.offer_time, "Offer cancelled"),
        )
        for offer_status, reservation_status, released_at, reason in outcomes:
            with self.subTest(status=offer_status):
                reservation = self.reservation(
                    status=reservation_status, released_at=released_at, release_reason=reason
                )
                reservation.save()
                offer = self.offer(reservation, status=offer_status)
                offer.full_clean()
                offer.save()
                offer.refresh_from_db()
                self.assertIsNone(offer.responded_at)

    def test_offer_rejects_unknown_status_and_response_without_rider_decision(self):
        reservation = self.reservation()
        reservation.save()
        self.assert_rejected_by_model_and_database(self.offer(reservation, status="UNKNOWN"))
        for status in (DeliveryOffer.Status.PENDING, DeliveryOffer.Status.EXPIRED, DeliveryOffer.Status.CANCELLED):
            with self.subTest(status=status):
                self.assert_rejected_by_model_and_database(
                    self.offer(reservation, status=status, responded_at=self.offer_time)
                )

    def test_offer_rejects_negative_pickup_distance(self):
        reservation = self.reservation()
        reservation.save()
        self.assert_rejected_by_model_and_database(self.offer(reservation, pickup_distance_km=-1))
