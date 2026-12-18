from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest import skipUnless
from unittest.mock import Mock, patch

from django.db import connection, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from accounts.models import RiderProfile, User
from dispatch.engine import DispatchEngine
from dispatch.models import DeliveryOffer, DispatchAttempt, DispatchJob, RiderReservation
from dispatch.offer_service import create_dispatch_offer
from dispatch.reservation_service import ReservationConflict, reserve_rider
from orders.models import Delivery

from .test_reservation_service import RESERVATION_SETTINGS, create_delivery, create_job, create_rider


OFFER_DATA = {"pickup_distance_km": 1.25, "estimated_duration_seconds": 100}


@override_settings(**RESERVATION_SETTINGS)
class CreateDispatchOfferTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.now = timezone.now().replace(microsecond=0)
        cls.customer = User.objects.create_user(username="offer-customer", role=User.Role.CUSTOMER)
        cls.rider = create_rider("offer-rider", cls.now)
        cls.job = create_job(cls.customer, cls.rider, cls.now)

    def create_offer(self, *, now=None, **metrics):
        with patch("django.utils.timezone.now", return_value=self.now if now is None else now):
            return create_dispatch_offer(self.job.pk, self.rider.pk, **(OFFER_DATA | metrics))

    def test_offer_reserves_selected_rider_and_leaves_delivery_placed(self):
        offer = self.create_offer()
        offer.refresh_from_db()
        self.rider.refresh_from_db()
        self.job.refresh_from_db()
        reservation = offer.reservation
        delivery = self.job.delivery

        self.assertIsInstance(offer, DeliveryOffer)
        self.assertEqual(offer.status, DeliveryOffer.Status.PENDING)
        self.assertEqual(offer.pickup_distance_km, OFFER_DATA["pickup_distance_km"])
        self.assertEqual(offer.estimated_duration_seconds, OFFER_DATA["estimated_duration_seconds"])
        self.assertIsNone(offer.responded_at)
        self.assertEqual(reservation.rider_id, self.rider.pk)
        self.assertEqual(reservation.dispatch_job_id, self.job.pk)
        self.assertEqual(reservation.status, RiderReservation.Status.ACTIVE)
        self.assertEqual(offer.offered_at, reservation.reserved_at)
        self.assertEqual(offer.expires_at, reservation.expires_at)
        self.assertEqual(offer.expires_at, self.now + timedelta(seconds=30))
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.RESERVED)
        self.assertEqual(self.job.status, DispatchJob.Status.WAITING_FOR_RESPONSE)
        self.assertEqual(delivery.status, Delivery.Status.PLACED)
        self.assertIsNone(delivery.assigned_rider_id)
        self.assertIsNone(delivery.assigned_at)

    def test_offer_uses_existing_active_reservation(self):
        with patch("django.utils.timezone.now", return_value=self.now):
            reservation = reserve_rider(self.job.pk, self.rider.pk)

        offer = self.create_offer(now=self.now + timedelta(seconds=5))

        self.assertEqual(offer.reservation_id, reservation.pk)
        self.assertEqual(offer.offered_at, reservation.reserved_at)
        self.assertEqual(offer.expires_at, reservation.expires_at)
        self.assertEqual(RiderReservation.objects.count(), 1)

    def test_offer_and_reservation_expiry_follow_earlier_dispatch_deadline(self):
        deadline = self.now + timedelta(seconds=7)
        DispatchJob.objects.filter(pk=self.job.pk).update(deadline_at=deadline)

        offer = self.create_offer()

        self.assertEqual(offer.expires_at, deadline)
        self.assertEqual(offer.reservation.expires_at, deadline)

    def test_repeat_returns_same_pending_offer_without_extending_or_rewriting_it(self):
        first = self.create_offer()

        repeated = self.create_offer(
            now=self.now + timedelta(seconds=5), pickup_distance_km=3.5, estimated_duration_seconds=350,
        )

        self.assertEqual(repeated.pk, first.pk)
        self.assertEqual(repeated.reservation_id, first.reservation_id)
        self.assertEqual(repeated.expires_at, first.expires_at)
        self.assertEqual(repeated.pickup_distance_km, first.pickup_distance_km)
        self.assertEqual(repeated.estimated_duration_seconds, first.estimated_duration_seconds)
        self.assertEqual(DeliveryOffer.objects.count(), 1)
        self.assertEqual(RiderReservation.objects.count(), 1)

    def test_pending_offer_at_expiry_cannot_be_reused_or_replaced(self):
        offer = self.create_offer()

        with self.assertRaises(ReservationConflict):
            self.create_offer(now=offer.expires_at)

        self.assertEqual(list(DeliveryOffer.objects.values_list("pk", flat=True)), [offer.pk])
        self.assertEqual(RiderReservation.objects.count(), 1)

    def test_terminal_offer_cannot_be_reused_or_replaced(self):
        offer = self.create_offer()
        DeliveryOffer.objects.filter(pk=offer.pk).update(status=DeliveryOffer.Status.CANCELLED)

        with self.assertRaises(ReservationConflict):
            self.create_offer(now=self.now + timedelta(seconds=1))

        offer.refresh_from_db()
        self.assertEqual(offer.status, DeliveryOffer.Status.CANCELLED)
        self.assertEqual(DeliveryOffer.objects.count(), 1)
        self.assertEqual(RiderReservation.objects.count(), 1)

    def test_offer_insert_failure_rolls_back_new_reservation_and_rider_update(self):
        def fail_offer_insert(**kwargs):
            self.assertTrue(RiderReservation.objects.filter(dispatch_job=self.job, rider=self.rider).exists())
            rider_availability = RiderProfile.objects.values_list("availability_status", flat=True).get(pk=self.rider.pk)
            self.assertEqual(rider_availability, RiderProfile.AvailabilityStatus.RESERVED)
            raise RuntimeError("Synthetic offer insert failure")

        with patch.object(DeliveryOffer.objects, "create", side_effect=fail_offer_insert) as create:
            with self.assertRaisesMessage(RuntimeError, "Synthetic offer insert failure"):
                self.create_offer()

        create.assert_called_once()
        self.rider.refresh_from_db()
        self.job.refresh_from_db()
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.AVAILABLE)
        self.assertEqual(self.job.status, DispatchJob.Status.CANDIDATE_READY)
        self.assertFalse(RiderReservation.objects.exists())
        self.assertFalse(DeliveryOffer.objects.exists())


@override_settings(**RESERVATION_SETTINGS)
class DispatchWorkerOfferFlagTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.now = timezone.now().replace(microsecond=0)
        cls.customer = User.objects.create_user(username="offer-engine-customer", role=User.Role.CUSTOMER)
        cls.rider = create_rider("offer-engine-rider", cls.now)
        cls.job = DispatchJob.objects.create(
            delivery=create_delivery(cls.customer),
            status=DispatchJob.Status.PENDING,
            next_retry_at=cls.now,
            deadline_at=cls.now + timedelta(seconds=120),
        )

    def process_candidate(self):
        ranker = Mock()
        ranker.rank_for_pickup.return_value = {
            "search_radius_km": 3,
            "search_history": [{"radius": 3, "candidates_found": 1}],
            "candidates": [{"rider_id": self.rider.pk, "distance_km": 1.25, "estimated_duration_seconds": 100}],
        }

        with patch("django.utils.timezone.now", return_value=self.now):
            self.assertTrue(DispatchEngine(ranker=ranker).process_next())

        self.job.refresh_from_db()
        self.rider.refresh_from_db()
        attempt = self.job.attempts.get()
        self.assertEqual(attempt.outcome, DispatchAttempt.Outcome.CANDIDATE_READY)
        self.assertEqual(attempt.selected_rider_id, self.rider.pk)
        self.assertEqual(attempt.estimated_pickup_seconds, 100)

    @override_settings(TRACKPULSE_ENABLE_DISPATCH_OFFERS=False)
    def test_disabled_worker_preserves_candidate_ready_flow(self):
        self.process_candidate()

        self.assertEqual(self.job.status, DispatchJob.Status.CANDIDATE_READY)
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.AVAILABLE)
        self.assertFalse(RiderReservation.objects.exists())
        self.assertFalse(DeliveryOffer.objects.exists())

    @override_settings(TRACKPULSE_ENABLE_DISPATCH_OFFERS=True)
    def test_enabled_worker_creates_offer_from_ranker_metrics(self):
        self.process_candidate()

        self.assertEqual(self.job.status, DispatchJob.Status.WAITING_FOR_RESPONSE)
        self.assertEqual(self.job.delivery.status, Delivery.Status.PLACED)
        self.assertIsNone(self.job.delivery.assigned_rider_id)
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.RESERVED)
        offer = DeliveryOffer.objects.select_related("reservation").get()
        self.assertEqual(offer.reservation.dispatch_job_id, self.job.pk)
        self.assertEqual(offer.reservation.rider_id, self.rider.pk)
        self.assertEqual(offer.status, DeliveryOffer.Status.PENDING)
        self.assertEqual(offer.pickup_distance_km, 1.25)
        self.assertEqual(offer.estimated_duration_seconds, 100)


    @override_settings(TRACKPULSE_ENABLE_DISPATCH_OFFERS=True)
    def test_reservation_conflict_returns_worker_job_to_retry_without_pending_offer(self):
        create_delivery(
            self.customer, assigned_rider=self.rider, assigned_at=self.now, status=Delivery.Status.ASSIGNED,
        )

        self.process_candidate()

        self.assertEqual(self.job.status, DispatchJob.Status.RETRY_SCHEDULED)
        self.assertIsNotNone(self.job.next_retry_at)
        self.assertIsNone(self.job.claim_token)
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.AVAILABLE)
        self.assertFalse(RiderReservation.objects.exists())
        self.assertFalse(DeliveryOffer.objects.exists())


@skipUnless(connection.vendor == "postgresql", "Offer concurrency uses PostgreSQL row locks.")
@override_settings(**RESERVATION_SETTINGS)
class CreateDispatchOfferConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.now = timezone.now().replace(microsecond=0)
        self.customer = User.objects.create_user(username="concurrent-offer-customer", role=User.Role.CUSTOMER)
        self.rider = create_rider("concurrent-offer-rider", self.now)
        self.job = create_job(self.customer, self.rider, self.now)

    @staticmethod
    def offer_in_new_connection(barrier, job_id, rider_id):
        try:
            with connections["default"].cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")
                cursor.execute("SELECT pg_backend_pid()")
                backend_pid = cursor.fetchone()[0]
            barrier.wait(timeout=5)
            try:
                offer = create_dispatch_offer(job_id, rider_id, **OFFER_DATA)
            except ReservationConflict as exc:
                return backend_pid, exc.code, None
            return backend_pid, None, offer.pk
        finally:
            connections.close_all()

    def race(self, other_job):
        barrier = Barrier(2)
        with patch("django.utils.timezone.now", return_value=self.now):
            with ThreadPoolExecutor(max_workers=2) as executor:
                calls = [
                    executor.submit(self.offer_in_new_connection, barrier, job_id, self.rider.pk)
                    for job_id in (self.job.pk, other_job.pk)
                ]
                first, second = [call.result(timeout=12) for call in calls]
        self.assertNotEqual(first[0], second[0])
        return first[1:], second[1:]

    def test_concurrent_calls_for_same_job_and_rider_return_same_offer(self):
        first, second = self.race(self.job)
        offer = DeliveryOffer.objects.get()

        self.assertEqual(first, (None, offer.pk))
        self.assertEqual(second, (None, offer.pk))
        self.assertEqual(RiderReservation.objects.count(), 1)
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, DispatchJob.Status.WAITING_FOR_RESPONSE)

    def test_concurrent_jobs_cannot_offer_same_rider_twice(self):
        other_job = create_job(self.customer, self.rider, self.now)
        first, second = self.race(other_job)
        offer = DeliveryOffer.objects.select_related("reservation__dispatch_job").get()

        self.assertCountEqual((first, second), ((None, offer.pk), ("rider_already_reserved", None)))
        self.assertEqual(RiderReservation.objects.count(), 1)
        winning_job = offer.reservation.dispatch_job
        self.assertIn(winning_job.pk, (self.job.pk, other_job.pk))
        self.assertEqual(winning_job.status, DispatchJob.Status.WAITING_FOR_RESPONSE)
        losing_job = DispatchJob.objects.get(pk=self.job.pk if winning_job.pk == other_job.pk else other_job.pk)
        self.assertEqual(losing_job.status, DispatchJob.Status.CANDIDATE_READY)
