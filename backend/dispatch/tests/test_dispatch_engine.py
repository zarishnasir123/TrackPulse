from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock, patch

from django.db import connection, connections, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from accounts.models import RiderProfile, User
from accounts.services import start_session
from dispatch.engine import DispatchEngine
from dispatch.models import DispatchAttempt, DispatchJob
from dispatch.scheduler import DispatchScheduler
from dispatch.services import DispatchConflict, cancel_delivery_dispatch, enqueue_delivery, retry_dispatch_job
from orders.models import Delivery, DeliveryStatusHistory, Order
from orders.services import cancel_order, create_order
from tracking.models import LatestRiderLocation
from tracking.routing import GraphUnavailable, OutsideServiceArea


PICKUP = (32.1877, 74.1945)
ORDER_DATA = {
    "pickup_address": "Demo pickup",
    "pickup_latitude": "32.187700",
    "pickup_longitude": "74.194500",
    "dropoff_address": "Demo drop-off",
    "dropoff_latitude": "32.191000",
    "dropoff_longitude": "74.198000",
}
NO_CANDIDATES = {
    "search_radius_km": None,
    "candidates": [],
    "search_history": [{"radius": radius, "candidates_found": 0} for radius in (3, 6, 10)],
}
DISPATCH_TEST_SETTINGS = {
    "TRACKPULSE_ENABLE_DISPATCH_OFFERS": False,
    "TRACKPULSE_DISPATCH_RETRY_SECONDS": 15,
    "TRACKPULSE_DISPATCH_DEADLINE_SECONDS": 120,
    "TRACKPULSE_DISPATCH_LEASE_SECONDS": 60,
    "TRACKPULSE_SEARCH_RADII_KM": (3, 6, 10),
    "TRACKPULSE_GPS_FRESHNESS_SECONDS": 15,
}


def available_rider(name, recorded_at):
    user = User.objects.create_user(username=name, role=User.Role.RIDER)
    rider = RiderProfile.objects.create(user=user, is_online=True)
    LatestRiderLocation.objects.create(
        rider=rider,
        latitude=Decimal("32.190000"),
        longitude=Decimal("74.200000"),
        recorded_at=recorded_at,
    )
    return rider


def ranked_riders(*riders):
    return {
        "search_radius_km": 3,
        "search_history": [{"radius": 3, "candidates_found": len(riders)}],
        "candidates": [
            {
                "rider_id": rider.pk,
                "username": rider.user.username,
                "geographic_distance_km": 0.6,
                "distance_km": 0.8,
                "estimated_duration_seconds": 100 + position,
                "estimated_duration_minutes": round((100 + position) / 60, 2),
            }
            for position, rider in enumerate(riders)
        ],
    }


@override_settings(**DISPATCH_TEST_SETTINGS)
class DispatchEngineTests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        self.customer = User.objects.create_user(username="dispatch-customer")
        with patch("django.utils.timezone.now", return_value=self.now):
            self.order = create_order(self.customer, ORDER_DATA)
        self.job = self.order.delivery.dispatch_jobs.get()
        self.scheduler = DispatchScheduler()
        self.ranker = Mock()
        self.engine = DispatchEngine(ranker=self.ranker)

    def process_at(self, moment):
        with patch("django.utils.timezone.now", return_value=moment):
            result = self.engine.process_next()
        self.job.refresh_from_db()
        return result

    def test_new_order_queues_one_automatic_job_and_enqueue_is_idempotent(self):
        self.assertEqual(self.job.status, DispatchJob.Status.PENDING)
        self.assertEqual(self.job.mode, DispatchJob.Mode.AUTOMATIC)
        self.assertEqual(self.job.attempt_count, 0)
        self.assertEqual(self.job.next_retry_at, self.now)
        self.assertEqual(self.job.deadline_at, self.now + timedelta(seconds=120))
        self.assertFalse(self.job.attempts.exists())

        later = self.now + timedelta(seconds=30)
        repeated_job = enqueue_delivery(self.order.delivery, now=later)
        self.assertEqual(repeated_job.pk, self.job.pk)
        self.assertEqual(repeated_job.deadline_at, self.job.deadline_at)

    def test_enqueue_failure_rolls_back_order_delivery_and_history(self):
        with patch("orders.services.enqueue_delivery", side_effect=RuntimeError("Queue insert aborted")):
            with self.assertRaisesMessage(RuntimeError, "Queue insert aborted"):
                create_order(self.customer, ORDER_DATA)

        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(Delivery.objects.count(), 1)
        self.assertEqual(DeliveryStatusHistory.objects.count(), 1)
        self.assertEqual(DispatchJob.objects.count(), 1)

    @override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
    def test_order_endpoint_returns_while_dispatch_job_is_pending(self):
        customer = User.objects.create_user(
            username="queue-api-customer",
            email="queue-api-customer@example.test",
            password="Fixture-Canyon-Lake-95!",
        )
        _, pair = start_session(customer.email, "Fixture-Canyon-Lake-95!", "Dispatch queue test")
        client = Client(enforce_csrf_checks=True)
        csrf = client.get(reverse("accounts:csrf")).json()["csrf_token"]
        with patch("dispatch.engine.RiderRankingService") as ranking_class:
            response = client.post(
                reverse("orders:orders"), ORDER_DATA, content_type="application/json",
                HTTP_X_CSRFTOKEN=csrf, HTTP_AUTHORIZATION=f"Bearer {pair.access_token}",
            )

        self.assertEqual(response.status_code, 201)
        job = DispatchJob.objects.get(delivery_id=response.json()["order"]["delivery"]["id"])
        self.assertEqual(job.status, DispatchJob.Status.PENDING)
        self.assertEqual(job.attempt_count, 0)
        ranking_class.assert_not_called()

    def test_worker_selects_best_rider_and_delivery_stays_placed(self):
        first = available_rider("fastest-rider", self.now)
        second = available_rider("second-rider", self.now)
        self.ranker.rank_for_pickup.return_value = ranked_riders(first, second)

        self.assertTrue(self.process_at(self.now))

        attempt = self.job.attempts.get()
        delivery = Delivery.objects.get(pk=self.job.delivery_id)
        self.assertEqual(self.job.status, DispatchJob.Status.CANDIDATE_READY)
        self.assertIsNone(self.job.next_retry_at)
        self.assertIsNone(self.job.claim_token)
        self.assertIsNone(self.job.lease_expires_at)
        self.assertEqual(attempt.attempt_number, 1)
        self.assertEqual(attempt.search_radius_km, 3)
        self.assertEqual(attempt.candidates_found, 2)
        self.assertEqual(attempt.selected_rider, first)
        self.assertEqual(attempt.estimated_pickup_seconds, 100)
        self.assertEqual(attempt.search_history, [{"radius": 3, "candidates_found": 2}])
        self.ranker.rank_for_pickup.assert_called_once_with(PICKUP, include_search_history=True)
        self.assertEqual(attempt.outcome, DispatchAttempt.Outcome.CANDIDATE_READY)
        self.assertEqual(attempt.completed_at, self.now)
        self.assertEqual(delivery.status, Delivery.Status.PLACED)
        self.assertIsNone(delivery.assigned_at)
        first.refresh_from_db()
        self.assertEqual(first.availability_status, RiderProfile.AvailabilityStatus.AVAILABLE)

    def test_no_candidate_schedules_retry_and_other_job_can_run(self):
        self.ranker.rank_for_pickup.return_value = NO_CANDIDATES
        self.assertTrue(self.process_at(self.now))
        self.assertEqual(self.job.status, DispatchJob.Status.RETRY_SCHEDULED)
        self.assertEqual(self.job.next_retry_at, self.now + timedelta(seconds=15))
        self.assertEqual(self.job.attempts.get().outcome, DispatchAttempt.Outcome.NO_CANDIDATES)
        attempt = self.job.attempts.get()
        self.assertEqual(attempt.search_radius_km, 10)
        self.assertEqual(attempt.search_history, NO_CANDIDATES["search_history"])
        self.assertIsNone(attempt.estimated_pickup_seconds)

        before_retry = self.now + timedelta(seconds=14)
        self.assertFalse(self.process_at(before_retry))
        self.assertEqual(self.ranker.rank_for_pickup.call_count, 1)
        with patch("django.utils.timezone.now", return_value=before_retry):
            other = create_order(self.customer, ORDER_DATA).delivery.dispatch_jobs.get()
        self.assertTrue(self.process_at(before_retry))
        other.refresh_from_db()
        self.assertEqual(other.status, DispatchJob.Status.RETRY_SCHEDULED)

        retry_time = self.now + timedelta(seconds=15)
        rider = available_rider("after-retry-rider", retry_time)
        self.ranker.rank_for_pickup.return_value = ranked_riders(rider)
        self.assertTrue(self.process_at(retry_time))
        self.assertEqual(self.job.status, DispatchJob.Status.CANDIDATE_READY)
        self.assertEqual(self.job.attempt_count, 2)
        self.assertEqual(
            list(self.job.attempts.order_by("attempt_number").values_list("outcome", flat=True)),
            [DispatchAttempt.Outcome.NO_CANDIDATES, DispatchAttempt.Outcome.CANDIDATE_READY],
        )

    def test_deadline_escalates_and_manual_restart_preserves_attempt_history(self):
        self.ranker.rank_for_pickup.return_value = NO_CANDIDATES
        self.assertTrue(self.process_at(self.now))
        cutoff = self.job.deadline_at
        self.process_at(cutoff)

        dispatcher = User.objects.create_user(username="dispatch-operator", role=User.Role.DISPATCHER)
        self.assertEqual(self.job.status, DispatchJob.Status.ESCALATED)
        self.assertIsNone(self.job.next_retry_at)
        self.assertEqual(self.ranker.rank_for_pickup.call_count, 1)

        reason = "A rider is now online near the pickup."
        restarted = retry_dispatch_job(self.job.pk, actor=dispatcher, reason=reason, now=cutoff)
        self.assertEqual(restarted.pk, self.job.pk)
        self.assertEqual(restarted.status, DispatchJob.Status.PENDING)
        self.assertEqual(restarted.mode, DispatchJob.Mode.AUTOMATIC)
        self.assertEqual(restarted.next_retry_at, cutoff)
        self.assertEqual(restarted.deadline_at, cutoff + timedelta(seconds=120))
        self.assertEqual(restarted.attempt_count, 1)
        intervention = restarted.interventions.get()
        self.assertEqual(intervention.actor, dispatcher)
        self.assertEqual(intervention.reason, reason)
        self.assertEqual(intervention.action, "dispatch.retry_requested")
        self.assertEqual(intervention.previous_status, DispatchJob.Status.ESCALATED)
        self.assertEqual(intervention.new_status, DispatchJob.Status.PENDING)
        self.assertIsNotNone(intervention.created_at)
        with self.assertRaises(DispatchConflict):
            retry_dispatch_job(self.job.pk, actor=dispatcher, reason=reason, now=cutoff)
        self.assertEqual(restarted.interventions.count(), 1)

        self.process_at(cutoff)
        self.assertEqual(self.job.attempt_count, 2)
        self.assertEqual(self.job.attempts.count(), 2)

    def test_rider_becoming_busy_during_ranking_is_excluded(self):
        unavailable = available_rider("became-busy", self.now)

        def finish_ranking(*args, **kwargs):
            RiderProfile.objects.filter(pk=unavailable.pk).update(
                availability_status=RiderProfile.AvailabilityStatus.BUSY
            )
            return ranked_riders(unavailable)

        self.ranker.rank_for_pickup.side_effect = finish_ranking
        self.process_at(self.now)

        attempt = self.job.attempts.get()
        self.assertEqual(self.job.status, DispatchJob.Status.RETRY_SCHEDULED)
        self.assertIsNone(attempt.selected_rider_id)
        self.assertEqual(attempt.outcome, DispatchAttempt.Outcome.NO_CANDIDATES)
        self.assertEqual(attempt.failure_reason, "ranked_riders_no_longer_eligible")

    def test_ranking_falls_back_when_first_rider_location_becomes_stale(self):
        stale = available_rider("stale-while-ranking", self.now - timedelta(seconds=14))
        fresh = available_rider("fresh-while-ranking", self.now)
        claim = self.scheduler.claim_next(now=self.now)
        self.ranker.rank_for_pickup.return_value = ranked_riders(stale, fresh)

        with patch("django.utils.timezone.now", return_value=self.now + timedelta(seconds=2)):
            self.assertTrue(self.engine.process_claim(claim))

        self.job.refresh_from_db()
        self.assertEqual(self.job.status, DispatchJob.Status.CANDIDATE_READY)
        attempt = self.job.attempts.get()
        self.assertEqual(attempt.selected_rider, fresh)
        self.assertEqual(attempt.estimated_pickup_seconds, 101)

    def test_temporary_graph_failure_retries_without_recording_diagnostics(self):
        private_note = "Test diagnostic has an internal graph path"
        self.ranker.rank_for_pickup.side_effect = GraphUnavailable(private_note)

        self.process_at(self.now)

        attempt = self.job.attempts.get()
        self.assertEqual(self.job.status, DispatchJob.Status.RETRY_SCHEDULED)
        self.assertEqual(attempt.outcome, DispatchAttempt.Outcome.ROUTING_UNAVAILABLE)
        self.assertNotIn(private_note, attempt.failure_reason)

    def test_out_of_area_pickup_escalates_for_human_intervention(self):
        self.ranker.rank_for_pickup.side_effect = OutsideServiceArea("Outside the test graph")

        self.process_at(self.now)

        self.assertEqual(self.job.status, DispatchJob.Status.ESCALATED)
        self.assertEqual(self.job.attempts.get().outcome, DispatchAttempt.Outcome.OUTSIDE_SERVICE_AREA)
        self.assertEqual(self.ranker.rank_for_pickup.call_count, 1)

    def test_expired_worker_lease_is_recovered_and_old_worker_cannot_save(self):
        original = self.scheduler.claim_next(now=self.now)
        self.job.refresh_from_db()
        recovery_at = self.job.lease_expires_at
        self.assertIsNone(self.scheduler.claim_next(now=recovery_at - timedelta(microseconds=1)))
        replacement = self.scheduler.claim_next(now=recovery_at)
        self.assertEqual(replacement.job_id, original.job_id)
        self.assertNotEqual(replacement.token, original.token)
        self.assertNotEqual(replacement.attempt_id, original.attempt_id)
        abandoned = DispatchAttempt.objects.get(pk=original.attempt_id)
        self.assertEqual(abandoned.outcome, DispatchAttempt.Outcome.LEASE_EXPIRED)
        self.assertEqual(abandoned.completed_at, recovery_at)

        self.ranker.rank_for_pickup.return_value = NO_CANDIDATES
        with patch("django.utils.timezone.now", return_value=recovery_at):
            self.assertFalse(self.engine.process_claim(original))
            self.assertTrue(self.engine.process_claim(replacement))
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, DispatchJob.Status.RETRY_SCHEDULED)
        self.assertEqual(self.job.attempt_count, 2)
        self.assertEqual(self.job.attempts.filter(outcome=DispatchAttempt.Outcome.NO_CANDIDATES).count(), 1)

    def test_deadline_during_valid_lease_discards_worker_result(self):
        rider = available_rider("deadline-rider", self.job.deadline_at)
        claim = self.scheduler.claim_next(now=self.job.deadline_at - timedelta(seconds=1))
        self.ranker.rank_for_pickup.return_value = ranked_riders(rider)
        with patch("django.utils.timezone.now", return_value=self.job.deadline_at):
            self.engine.process_claim(claim)

        self.job.refresh_from_db()
        self.assertEqual(self.job.status, DispatchJob.Status.ESCALATED)
        attempt = self.job.attempts.get()
        self.assertEqual(attempt.outcome, DispatchAttempt.Outcome.DEADLINE_REACHED)
        self.assertIsNone(attempt.selected_rider_id)

    def test_cancelling_a_claimed_order_closes_attempt_and_invalidates_claim(self):
        claim = self.scheduler.claim_next(now=self.now)
        with patch("django.utils.timezone.now", return_value=self.now):
            cancel_order(self.customer, self.order.pk)
            self.ranker.rank_for_pickup.return_value = NO_CANDIDATES
            self.assertFalse(self.engine.process_claim(claim))

        self.job.refresh_from_db()
        self.assertEqual(self.job.status, DispatchJob.Status.CANCELLED)
        self.assertIsNone(self.job.claim_token)
        self.assertIsNone(self.job.next_retry_at)
        self.assertEqual(self.job.attempts.get().outcome, DispatchAttempt.Outcome.CANCELLED)
        self.assertIsNone(self.scheduler.claim_next(now=self.now + timedelta(seconds=30)))


@skipUnlessDBFeature("has_select_for_update_skip_locked")
@override_settings(**DISPATCH_TEST_SETTINGS)
class DispatchWorkerConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.now = timezone.now()
        self.customer = User.objects.create_user(username="concurrent-dispatch-customer")

    def create_job(self):
        with patch("django.utils.timezone.now", return_value=self.now):
            return create_order(self.customer, ORDER_DATA).delivery.dispatch_jobs.get()

    @staticmethod
    def claim_in_separate_connection(now):
        try:
            return DispatchScheduler().claim_next(now=now)
        finally:
            connections.close_all()

    def test_concurrent_worker_skips_locked_job_and_claims_another(self):
        locked_job = self.create_job()
        available_job = self.create_job()

        with ThreadPoolExecutor(max_workers=1) as worker:
            with transaction.atomic():
                DispatchJob.objects.select_for_update().get(pk=locked_job.pk)
                claim = worker.submit(self.claim_in_separate_connection, self.now).result(timeout=5)

        self.assertEqual(claim.job_id, available_job.pk)
        self.assertEqual(DispatchScheduler().claim_next(now=self.now).job_id, locked_job.pk)
        self.assertIsNone(DispatchScheduler().claim_next(now=self.now))
        self.assertEqual(DispatchAttempt.objects.count(), 2)

    def test_cancellation_closes_an_attempt_claimed_during_cancellation(self):
        job = self.create_job()
        claim_time = self.now + timedelta(seconds=1)

        with ThreadPoolExecutor(max_workers=1) as worker:
            def claim_before_job_lock(delivery, **kwargs):
                # The delivery is locked, so finalization waits while search can be claimed.
                claim = worker.submit(self.claim_in_separate_connection, claim_time).result(timeout=5)
                self.assertIsNotNone(claim)
                self.assertEqual(claim.job_id, job.pk)
                with patch("django.utils.timezone.now", return_value=claim_time):
                    return cancel_delivery_dispatch(delivery, **kwargs)

            with (
                patch("orders.delivery_exceptions.cancel_delivery_dispatch", side_effect=claim_before_job_lock),
                patch("django.utils.timezone.now", return_value=self.now),
            ):
                cancel_order(self.customer, job.delivery.order_id)

        job.refresh_from_db()
        self.assertEqual(job.status, DispatchJob.Status.CANCELLED)
        self.assertEqual(job.delivery.status, Delivery.Status.CANCELLED)
        self.assertEqual(job.delivery.cancelled_at, self.now)
        attempt = job.attempts.get()
        self.assertEqual(attempt.outcome, DispatchAttempt.Outcome.CANCELLED)
        self.assertEqual(attempt.started_at, claim_time)
        self.assertEqual(attempt.completed_at, claim_time)

    def test_routing_runs_outside_transaction_and_honors_concurrent_cancellation(self):
        job = self.create_job()
        claim = DispatchScheduler().claim_next(now=self.now)
        candidate = available_rider("cancellation-rider", self.now)

        order_id = job.delivery.order_id

        def cancel_in_separate_connection():
            try:
                cancel_order(self.customer, order_id)
            finally:
                connections.close_all()

        def finish_ranking(*args, **kwargs):
            self.assertFalse(connection.in_atomic_block)
            with ThreadPoolExecutor(max_workers=1) as canceller:
                canceller.submit(cancel_in_separate_connection).result(timeout=5)
            return ranked_riders(candidate)

        ranker = Mock()
        ranker.rank_for_pickup.side_effect = finish_ranking
        with patch("django.utils.timezone.now", return_value=self.now):
            self.assertFalse(DispatchEngine(ranker=ranker).process_claim(claim))

        job.refresh_from_db()
        self.assertEqual(job.status, DispatchJob.Status.CANCELLED)
        attempt = job.attempts.get()
        self.assertEqual(attempt.outcome, DispatchAttempt.Outcome.CANCELLED)
        self.assertIsNone(attempt.selected_rider_id)
