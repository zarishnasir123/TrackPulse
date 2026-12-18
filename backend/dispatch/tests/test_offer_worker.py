from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import Mock, patch

from django.db import connections
from django.test import TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.utils import timezone

from accounts.models import RiderProfile, User
from dispatch.engine import DispatchEngine
from dispatch.models import DeliveryOffer, DispatchAttempt, DispatchJob, RiderReservation
from dispatch.reservation_service import reserve_rider
from dispatch.scheduler import DispatchScheduler
from orders.models import Delivery
from orders.services import create_order
from tracking.models import LatestRiderLocation

from .test_dispatch_engine import DISPATCH_TEST_SETTINGS, ORDER_DATA, ranked_riders
from .test_reservation_service import create_delivery, create_job, create_rider


OFFER_WORKER_SETTINGS = {
    **DISPATCH_TEST_SETTINGS,
    "TRACKPULSE_ENABLE_DISPATCH_OFFERS": True,
    "TRACKPULSE_RIDER_RESERVATION_SECONDS": 30,
}


def queue_job(customer, now):
    with patch("django.utils.timezone.now", return_value=now):
        return create_order(customer, ORDER_DATA).delivery.dispatch_jobs.get()


def ranked_engine(*riders):
    ranker = Mock()
    ranker.rank_for_pickup.return_value = ranked_riders(*riders)
    return DispatchEngine(ranker=ranker)


class CommittedOfferAssertions:
    def assert_committed_offer(self, job, rider, *, deadline_at, attempt_count, pickup_seconds):
        job.refresh_from_db()
        self.assertEqual(job.status, DispatchJob.Status.WAITING_FOR_RESPONSE)
        self.assertEqual(job.attempt_count, attempt_count)
        self.assertEqual(job.deadline_at, deadline_at)
        self.assertIsNone(job.next_retry_at)
        self.assertIsNone(job.claim_token)
        self.assertIsNone(job.lease_expires_at)

        attempt = job.attempts.get(attempt_number=attempt_count)
        self.assertEqual(attempt.outcome, DispatchAttempt.Outcome.CANDIDATE_READY)
        self.assertEqual(attempt.selected_rider_id, rider.pk)
        self.assertEqual(attempt.estimated_pickup_seconds, pickup_seconds)

        reservation = job.reservations.get(status=RiderReservation.Status.ACTIVE)
        self.assertEqual(reservation.rider_id, rider.pk)
        self.assertEqual(reservation.offer.status, DeliveryOffer.Status.PENDING)
        self.assertEqual(reservation.offer.estimated_duration_seconds, pickup_seconds)
        self.assertEqual(reservation.offer.expires_at, reservation.expires_at)
        self.assertLessEqual(reservation.offer.expires_at, deadline_at)

        rider.refresh_from_db()
        self.assertEqual(rider.availability_status, RiderProfile.AvailabilityStatus.RESERVED)
        self.assertEqual(job.delivery.status, Delivery.Status.PLACED)
        self.assertIsNone(job.delivery.assigned_rider_id)
        self.assertIsNone(job.delivery.assigned_at)


@override_settings(**OFFER_WORKER_SETTINGS)
class OfferWorkerRecoveryTests(CommittedOfferAssertions, TestCase):
    def setUp(self):
        self.now = timezone.now().replace(microsecond=0)
        self.customer = User.objects.create_user(username="offer-worker-customer", role=User.Role.CUSTOMER)
        self.first_rider = create_rider("offer-worker-best", self.now)
        self.second_rider = create_rider("offer-worker-fallback", self.now)

    def process_next(self, engine, *, now=None):
        with patch("django.utils.timezone.now", return_value=self.now if now is None else now):
            return engine.process_next()

    def process_claim(self, engine, claim, *, now):
        with patch("django.utils.timezone.now", return_value=now):
            return engine.process_claim(claim)

    def test_active_delivery_conflict_uses_next_ranked_rider_in_same_attempt(self):
        job = queue_job(self.customer, self.now)
        create_delivery(
            self.customer, assigned_rider=self.first_rider, assigned_at=self.now, status=Delivery.Status.ASSIGNED,
        )

        self.assertTrue(self.process_next(ranked_engine(self.first_rider, self.second_rider)))

        self.assert_committed_offer(
            job, self.second_rider, deadline_at=self.now + timedelta(seconds=120),
            attempt_count=1, pickup_seconds=101,
        )
        self.assertEqual(job.attempts.count(), 1)
        self.assertEqual(job.attempts.get().candidates_found, 2)
        self.assertFalse(RiderReservation.objects.filter(rider=self.first_rider).exists())

    def test_legacy_candidate_ready_is_recovered_with_new_offer(self):
        job = create_job(self.customer, self.first_rider, self.now)

        self.assertTrue(self.process_next(ranked_engine(self.first_rider)))

        self.assert_committed_offer(
            job, self.first_rider, deadline_at=self.now + timedelta(seconds=120),
            attempt_count=2, pickup_seconds=100,
        )
        self.assertEqual(list(job.attempts.order_by("attempt_number").values_list("outcome", flat=True)), [
            DispatchAttempt.Outcome.CANDIDATE_READY, DispatchAttempt.Outcome.CANDIDATE_READY,
        ])

    def test_legacy_candidate_ready_at_deadline_escalates_without_offer(self):
        job = create_job(self.customer, self.first_rider, self.now)
        engine = ranked_engine(self.first_rider)

        self.process_next(engine, now=job.deadline_at)

        job.refresh_from_db()
        self.assertEqual(job.status, DispatchJob.Status.ESCALATED)
        self.assertEqual(job.deadline_at, self.now + timedelta(seconds=120))
        self.assertIsNone(job.next_retry_at)
        self.assertEqual(job.attempts.count(), 1)
        self.assertFalse(DeliveryOffer.objects.exists())
        engine.ranker.rank_for_pickup.assert_not_called()

    def test_legacy_candidate_with_live_reservation_is_not_reclaimed(self):
        job = create_job(self.customer, self.first_rider, self.now)
        with patch("django.utils.timezone.now", return_value=self.now):
            reservation = reserve_rider(job.pk, self.first_rider.pk)
        engine = ranked_engine(self.first_rider)

        self.assertFalse(self.process_next(engine))

        job.refresh_from_db()
        reservation.refresh_from_db()
        self.assertEqual(job.status, DispatchJob.Status.CANDIDATE_READY)
        self.assertEqual(reservation.status, RiderReservation.Status.ACTIVE)
        self.assertEqual(job.attempts.count(), 1)
        self.assertFalse(DeliveryOffer.objects.exists())
        engine.ranker.rank_for_pickup.assert_not_called()

    @override_settings(TRACKPULSE_ENABLE_DISPATCH_OFFERS=False)
    def test_legacy_candidate_remains_untouched_with_offers_disabled(self):
        job = create_job(self.customer, self.first_rider, self.now)
        engine = ranked_engine(self.first_rider)

        self.assertFalse(self.process_next(engine))

        job.refresh_from_db()
        self.assertEqual(job.status, DispatchJob.Status.CANDIDATE_READY)
        self.assertEqual(job.attempts.count(), 1)
        self.assertFalse(DeliveryOffer.objects.exists())
        engine.ranker.rank_for_pickup.assert_not_called()

    def test_expired_and_superseded_claim_cannot_create_an_offer(self):
        job = queue_job(self.customer, self.now)
        scheduler = DispatchScheduler()
        old_claim = scheduler.claim_next(now=self.now)
        job.refresh_from_db()
        recovery_at = job.lease_expires_at
        deadline_at = job.deadline_at
        engine = ranked_engine(self.first_rider)
        LatestRiderLocation.objects.filter(rider=self.first_rider).update(recorded_at=recovery_at)

        self.assertFalse(self.process_claim(engine, old_claim, now=recovery_at))
        self.assertFalse(RiderReservation.objects.exists())
        self.assertFalse(DeliveryOffer.objects.exists())

        replacement = scheduler.claim_next(now=recovery_at)
        self.assertNotEqual(old_claim.token, replacement.token)
        self.assertFalse(self.process_claim(engine, old_claim, now=recovery_at))
        self.assertFalse(RiderReservation.objects.exists())
        self.assertFalse(DeliveryOffer.objects.exists())

        job.refresh_from_db()
        self.assertEqual(job.claim_token, replacement.token)
        self.assertEqual(job.attempts.get(pk=old_claim.attempt_id).outcome, DispatchAttempt.Outcome.LEASE_EXPIRED)
        self.assertTrue(self.process_claim(engine, replacement, now=recovery_at))
        self.assert_committed_offer(
            job, self.first_rider, deadline_at=deadline_at, attempt_count=2, pickup_seconds=100,
        )

    def test_worker_interrupted_before_commit_leaves_a_recoverable_claim(self):
        job = queue_job(self.customer, self.now)
        scheduler = DispatchScheduler()
        claim = scheduler.claim_next(now=self.now)
        engine = ranked_engine(self.first_rider)

        def interrupt_after_reservation(**fields):
            self.assertTrue(RiderReservation.objects.filter(dispatch_job_id=job.pk).exists())
            raise KeyboardInterrupt

        with patch.object(DeliveryOffer.objects, "create", side_effect=interrupt_after_reservation) as insert:
            with self.assertRaises(KeyboardInterrupt):
                self.process_claim(engine, claim, now=self.now)

        insert.assert_called_once()
        job.refresh_from_db()
        self.first_rider.refresh_from_db()
        self.assertEqual(job.status, DispatchJob.Status.SEARCHING)
        self.assertEqual(job.claim_token, claim.token)
        self.assertEqual(job.attempts.get().outcome, DispatchAttempt.Outcome.RUNNING)
        self.assertEqual(self.first_rider.availability_status, RiderProfile.AvailabilityStatus.AVAILABLE)
        self.assertFalse(job.reservations.exists())
        self.assertFalse(DeliveryOffer.objects.exists())

        recovery_at = job.lease_expires_at
        LatestRiderLocation.objects.filter(rider=self.first_rider).update(recorded_at=recovery_at)
        self.assertTrue(self.process_next(engine, now=recovery_at))
        self.assert_committed_offer(
            job, self.first_rider, deadline_at=self.now + timedelta(seconds=120),
            attempt_count=2, pickup_seconds=100,
        )


@override_settings(**OFFER_WORKER_SETTINGS)
class OfferWorkerConcurrencyTests(CommittedOfferAssertions, TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update_skip_locked")
    def test_two_workers_ranking_same_best_rider_offer_distinct_riders_without_retry(self):
        now = timezone.now().replace(microsecond=0)
        customer_one = User.objects.create_user(username="offer-race-customer-one", role=User.Role.CUSTOMER)
        customer_two = User.objects.create_user(username="offer-race-customer-two", role=User.Role.CUSTOMER)
        first_job = queue_job(customer_one, now)
        second_job = queue_job(customer_two, now)
        first_rider = create_rider("offer-race-best-rider", now)
        second_rider = create_rider("offer-race-other-rider", now)
        riders = {first_rider.pk: first_rider, second_rider.pk: second_rider}
        ranking = ranked_riders(first_rider, second_rider)
        barrier = Barrier(2)

        def ranked_after_both_jobs_are_claimed(pickup, **options):
            barrier.wait(timeout=5)
            return ranking

        def process_in_new_connection():
            try:
                with connections["default"].cursor() as cursor:
                    cursor.execute("SET lock_timeout = '5s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    pid = cursor.fetchone()[0]

                ranker = Mock()
                ranker.rank_for_pickup.side_effect = ranked_after_both_jobs_are_claimed
                processed = DispatchEngine(ranker=ranker).process_next()
                return pid, processed, ranker.rank_for_pickup.call_count
            finally:
                connections.close_all()

        with patch("django.utils.timezone.now", return_value=now):
            with ThreadPoolExecutor(max_workers=2) as executor:
                calls = [executor.submit(process_in_new_connection) for _ in range(2)]
                first, second = [call.result(timeout=12) for call in calls]

        self.assertNotEqual(first[0], second[0])
        self.assertEqual(first[1:], (True, 1))
        self.assertEqual(second[1:], (True, 1))
        offers = {
            offer.reservation.dispatch_job_id: offer
            for offer in DeliveryOffer.objects.select_related("reservation")
        }
        self.assertEqual(set(offers), {first_job.pk, second_job.pk})
        self.assertCountEqual([offer.reservation.rider_id for offer in offers.values()], list(riders))
        for job in (first_job, second_job):
            rider = riders[offers[job.pk].reservation.rider_id]
            pickup_seconds = 100 if rider.pk == first_rider.pk else 101
            self.assert_committed_offer(
                job, rider, deadline_at=now + timedelta(seconds=120),
                attempt_count=1, pickup_seconds=pickup_seconds,
            )
            self.assertEqual(job.attempts.count(), 1)
            self.assertEqual(job.attempts.get().candidates_found, 2)
