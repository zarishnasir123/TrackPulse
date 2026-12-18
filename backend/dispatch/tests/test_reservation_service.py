from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.db import IntegrityError, connection, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from accounts.models import RiderProfile, User
from dispatch.models import DeliveryOffer, DispatchAttempt, DispatchJob, RiderReservation
from dispatch.reservation_service import ReservationConflict, ReservationNotFound, reserve_rider
from orders.models import ACTIVE_DELIVERY_STATUSES, Delivery, Order
from tracking.models import LatestRiderLocation


RESERVATION_SETTINGS = {
    "TRACKPULSE_RIDER_RESERVATION_SECONDS": 30,
    "TRACKPULSE_GPS_FRESHNESS_SECONDS": 15,
}
ORDER_DATA = {
    "pickup_address": "Demo Gujranwala pickup",
    "pickup_latitude": Decimal("32.187700"),
    "pickup_longitude": Decimal("74.194500"),
    "dropoff_address": "Demo Gujranwala drop-off",
    "dropoff_latitude": Decimal("32.191000"),
    "dropoff_longitude": Decimal("74.198000"),
}


def create_rider(username, now):
    user = User.objects.create_user(username=username, role=User.Role.RIDER)
    rider = RiderProfile.objects.create(user=user, is_online=True)
    LatestRiderLocation.objects.create(
        rider=rider, latitude=Decimal("32.189000"), longitude=Decimal("74.195000"), recorded_at=now,
    )
    return rider


def create_delivery(customer, **state):
    order = Order.objects.create(customer=customer, **ORDER_DATA)
    return Delivery.objects.create(order=order, **state)


def create_candidate(job, rider, now, attempt_number=1):
    return DispatchAttempt.objects.create(
        dispatch_job=job,
        attempt_number=attempt_number,
        search_radius_km=Decimal("3"),
        search_history=[{"radius": 3, "candidates_found": 1}],
        candidates_found=1,
        selected_rider=rider,
        estimated_pickup_seconds=100,
        outcome=DispatchAttempt.Outcome.CANDIDATE_READY,
        started_at=now - timedelta(seconds=2),
        completed_at=now - timedelta(seconds=1),
    )


def create_job(customer, candidate, now):
    job = DispatchJob.objects.create(
        delivery=create_delivery(customer),
        status=DispatchJob.Status.CANDIDATE_READY,
        attempt_count=1,
        deadline_at=now + timedelta(seconds=120),
    )
    create_candidate(job, candidate, now)
    return job


@override_settings(**RESERVATION_SETTINGS)
class ReserveRiderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.now = timezone.now().replace(microsecond=0)
        cls.customer = User.objects.create_user(username="reserve-customer", role=User.Role.CUSTOMER)
        cls.rider = create_rider("reserve-rider", cls.now)
        cls.other_rider = create_rider("reserve-other-rider", cls.now)
        cls.job = create_job(cls.customer, cls.rider, cls.now)

    def reserve(self, *, job_id=None, rider_id=None, now=None):
        with patch("django.utils.timezone.now", return_value=now if now is not None else self.now):
            return reserve_rider(
                self.job.pk if job_id is None else job_id,
                self.rider.pk if rider_id is None else rider_id,
            )

    def assert_conflict(self, code, **kwargs):
        with self.assertRaises(ReservationConflict) as caught:
            self.reserve(**kwargs)
        self.assertEqual(caught.exception.code, code)

    def test_valid_candidate_gets_a_thirty_second_reservation(self):
        reservation = self.reserve()

        self.assertIsInstance(reservation, RiderReservation)
        self.assertEqual(reservation.rider_id, self.rider.pk)
        self.assertEqual(reservation.dispatch_job_id, self.job.pk)
        self.assertEqual(reservation.status, RiderReservation.Status.ACTIVE)
        self.assertEqual(reservation.reserved_at, self.now)
        self.assertEqual(reservation.expires_at, self.now + timedelta(seconds=30))
        self.assertIsNone(reservation.released_at)
        self.rider.refresh_from_db()
        self.job.refresh_from_db()
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.RESERVED)
        self.assertEqual(self.job.status, DispatchJob.Status.CANDIDATE_READY)
        self.assertEqual(self.job.delivery.status, Delivery.Status.PLACED)
        self.assertIsNone(self.job.delivery.assigned_rider_id)
        self.assertIsNone(self.job.delivery.assigned_at)
        self.assertFalse(DeliveryOffer.objects.filter(reservation=reservation).exists())

    def test_reservation_expiry_is_capped_by_dispatch_deadline(self):
        deadline = self.now + timedelta(seconds=7)
        DispatchJob.objects.filter(pk=self.job.pk).update(deadline_at=deadline)
        self.assertEqual(self.reserve().expires_at, deadline)

    def test_same_active_reservation_is_idempotent_without_extending_its_expiry(self):
        original = self.reserve()

        repeated = self.reserve(now=self.now + timedelta(seconds=5))

        self.assertEqual(repeated.pk, original.pk)
        self.assertEqual(repeated.expires_at, original.expires_at)
        self.assertEqual(RiderReservation.objects.count(), 1)

    def test_expired_reservation_cannot_be_reused_or_replaced(self):
        original = self.reserve()
        LatestRiderLocation.objects.filter(rider=self.rider).update(recorded_at=original.expires_at)

        self.assert_conflict("reservation_expired", now=original.expires_at)

        self.assertEqual(list(RiderReservation.objects.values_list("pk", flat=True)), [original.pk])

    def test_missing_job_and_rider_produce_distinct_errors(self):
        cases = (
            ({"job_id": self.job.pk + 1_000}, "job_not_found"),
            ({"rider_id": self.rider.pk + 1_000}, "rider_not_found"),
        )
        for kwargs, code in cases:
            with self.subTest(code=code), self.assertRaises(ReservationNotFound) as caught:
                self.reserve(**kwargs)
            self.assertEqual(caught.exception.code, code)

    def test_cancelled_or_assigned_deliveries_cannot_be_reserved(self):
        cases = (
            (Delivery.Status.CANCELLED, self.now, None, None),
            (Delivery.Status.ASSIGNED, None, self.now, self.other_rider.pk),
            (Delivery.Status.PLACED, None, self.now, None),
            (Delivery.Status.PLACED, None, None, self.other_rider.pk),
        )
        for status, cancelled_at, assigned_at, assigned_rider_id in cases:
            with self.subTest(status=status, assigned_at=assigned_at, assigned_rider_id=assigned_rider_id):
                Delivery.objects.filter(pk=self.job.delivery_id).update(
                    status=status, cancelled_at=cancelled_at, assigned_at=assigned_at,
                    assigned_rider_id=assigned_rider_id,
                )
                self.assert_conflict("delivery_not_dispatchable")
        self.assertFalse(RiderReservation.objects.exists())

    def test_dispatch_deadline_must_be_in_the_future(self):
        DispatchJob.objects.filter(pk=self.job.pk).update(deadline_at=self.now)
        self.assert_conflict("dispatch_deadline_expired")

    def test_job_must_be_candidate_ready(self):
        DispatchJob.objects.filter(pk=self.job.pk).update(status=DispatchJob.Status.ESCALATED)
        self.assert_conflict("job_not_candidate_ready")

    def test_reservation_blocks_the_same_rider_from_another_job(self):
        other_job = create_job(self.customer, self.rider, self.now)
        original = self.reserve()

        self.assert_conflict("rider_already_reserved", job_id=other_job.pk)

        self.assertEqual(list(RiderReservation.objects.values_list("pk", flat=True)), [original.pk])

    def test_reservation_blocks_a_different_rider_for_the_same_job(self):
        original = self.reserve()
        create_candidate(self.job, self.other_rider, self.now, attempt_number=2)
        DispatchJob.objects.filter(pk=self.job.pk).update(attempt_count=2)

        self.assert_conflict("job_already_reserved", rider_id=self.other_rider.pk)

        self.assertEqual(list(RiderReservation.objects.values_list("pk", flat=True)), [original.pk])

    def test_rider_must_match_the_latest_persisted_selection(self):
        self.assert_conflict("rider_not_selected", rider_id=self.other_rider.pk)
        create_candidate(self.job, self.other_rider, self.now, attempt_number=2)
        DispatchJob.objects.filter(pk=self.job.pk).update(attempt_count=2)

        self.assert_conflict("rider_not_selected")

        self.assertFalse(RiderReservation.objects.exists())

    def test_candidate_ready_status_requires_actual_successful_attempt(self):
        self.job.attempts.all().delete()

        self.assert_conflict("rider_not_selected")

        self.assertFalse(RiderReservation.objects.exists())

    def test_offline_or_busy_riders_are_ineligible(self):
        for online, availability in (
            (False, RiderProfile.AvailabilityStatus.AVAILABLE),
            (True, RiderProfile.AvailabilityStatus.BUSY),
        ):
            with self.subTest(online=online, availability=availability):
                RiderProfile.objects.filter(pk=self.rider.pk).update(
                    is_online=online, availability_status=availability,
                )
                self.assert_conflict("rider_not_eligible")

    def test_inactive_user_or_user_without_rider_role_is_ineligible(self):
        for active, role in ((False, User.Role.RIDER), (True, User.Role.CUSTOMER)):
            with self.subTest(active=active, role=role):
                User.objects.filter(pk=self.rider.user_id).update(is_active=active, role=role)
                self.assert_conflict("rider_not_eligible")

    def test_missing_or_stale_gps_is_ineligible(self):
        LatestRiderLocation.objects.filter(rider=self.rider).update(
            recorded_at=self.now - timedelta(seconds=16),
        )
        self.assert_conflict("rider_not_eligible")
        LatestRiderLocation.objects.filter(rider=self.rider).delete()
        self.assert_conflict("rider_not_eligible")

    def test_rider_who_moved_outside_selected_search_radius_is_rejected(self):
        # About 5 km from pickup, so inside a 10 km search but outside this attempt's 3 km.
        LatestRiderLocation.objects.filter(rider=self.rider).update(latitude=Decimal("32.140000"))
        self.assert_conflict("rider_outside_search_radius")

    def test_ongoing_delivery_blocks_otherwise_available_rider(self):
        assigned = create_delivery(
            self.customer, assigned_rider=self.rider, assigned_at=self.now, status=Delivery.Status.ASSIGNED,
        )
        for status in ACTIVE_DELIVERY_STATUSES:
            with self.subTest(status=status):
                Delivery.objects.filter(pk=assigned.pk).update(
                    status=status, picked_up_at=self.now if status in (
                        Delivery.Status.RETURN_REQUIRED, Delivery.Status.RETURNING,
                    ) else None,
                )
                self.assert_conflict("rider_has_active_delivery")
        self.assertFalse(RiderReservation.objects.exists())

    def test_failure_updating_rider_rolls_back_reservation(self):
        with patch.object(RiderProfile, "save", side_effect=RuntimeError("Rider update failed")):
            with self.assertRaisesMessage(RuntimeError, "Rider update failed"):
                self.reserve()

        self.rider.refresh_from_db()
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.AVAILABLE)
        self.assertFalse(RiderReservation.objects.exists())

    def test_unexpected_database_integrity_error_is_not_translated(self):
        with patch.object(RiderReservation, "save", side_effect=IntegrityError("Unexpected integrity failure")):
            with self.assertRaisesMessage(IntegrityError, "Unexpected integrity failure"):
                self.reserve()

        self.rider.refresh_from_db()
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.AVAILABLE)
        self.assertFalse(RiderReservation.objects.exists())


    @override_settings(TRACKPULSE_RIDER_RESERVATION_SECONDS=12)
    def test_reservation_duration_can_be_configured(self):
        self.assertEqual(self.reserve().expires_at, self.now + timedelta(seconds=12))

    def test_a_failed_latest_attempt_invalidates_an_older_candidate(self):
        self.job.attempts.create(
            attempt_number=2, outcome=DispatchAttempt.Outcome.NO_CANDIDATES,
            started_at=self.now - timedelta(seconds=1), completed_at=self.now,
        )
        DispatchJob.objects.filter(pk=self.job.pk).update(attempt_count=2)

        self.assert_conflict("rider_not_selected")

    def test_named_unique_violations_are_translated_after_rollback(self):
        other_job = create_job(self.customer, self.rider, self.now)
        create = RiderReservation.objects.create
        for conflict_code, conflicting_fields in (
            ("rider_already_reserved", {"dispatch_job": other_job}),
            ("job_already_reserved", {"rider": self.other_rider}),
        ):
            def create_conflicting_reservation(**fields):
                create(**{**fields, **conflicting_fields})
                return create(**fields)

            with self.subTest(conflict=conflict_code):
                with patch.object(RiderReservation.objects, "create", side_effect=create_conflicting_reservation):
                    with self.assertLogs("dispatch.reservation_service", level="WARNING") as logs:
                        self.assert_conflict(conflict_code)
                self.assertEqual(logs.records[0].conflict_code, conflict_code)
                self.assertFalse(RiderReservation.objects.exists())

        self.assertEqual(self.reserve().status, RiderReservation.Status.ACTIVE)

    def test_only_new_reservation_logs_after_commit(self):
        with self.assertLogs("dispatch.reservation_service", level="INFO") as logs:
            with self.captureOnCommitCallbacks(execute=True) as callbacks:
                reservation = self.reserve()
                self.assertEqual(self.reserve().pk, reservation.pk)

        self.assertEqual(len(callbacks), 1)
        self.assertEqual(len(logs.records), 1)
        self.assertEqual(logs.records[0].getMessage(), "rider_reservation_created")
        self.assertEqual(logs.records[0].dispatch_job_id, self.job.pk)
        self.assertEqual(logs.records[0].rider_profile_id, self.rider.pk)
        self.assertEqual(logs.records[0].reservation_id, str(reservation.pk))


@skipUnless(connection.vendor == "postgresql", "Reservation concurrency uses PostgreSQL row locks.")
@override_settings(**RESERVATION_SETTINGS)
class ReserveRiderConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.now = timezone.now().replace(microsecond=0)
        self.customer = User.objects.create_user(username="concurrent-reserve-customer")
        self.rider = create_rider("concurrent-reserve-rider", self.now)
        self.job = create_job(self.customer, self.rider, self.now)

    @staticmethod
    def reserve_in_new_connection(barrier, job_id, rider_id):
        try:
            with connections["default"].cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")
                cursor.execute("SELECT pg_backend_pid()")
                backend_pid = cursor.fetchone()[0]
            barrier.wait(timeout=5)
            try:
                reservation = reserve_rider(job_id, rider_id)
            except ReservationConflict as exc:
                return backend_pid, exc.code, None
            return backend_pid, None, reservation.pk
        finally:
            connections.close_all()

    def race(self, other_job):
        barrier = Barrier(2)
        with patch("django.utils.timezone.now", return_value=self.now):
            with ThreadPoolExecutor(max_workers=2) as executor:
                calls = [
                    executor.submit(self.reserve_in_new_connection, barrier, job_id, self.rider.pk)
                    for job_id in (self.job.pk, other_job.pk)
                ]
                first, second = [call.result(timeout=12) for call in calls]
        self.assertNotEqual(first[0], second[0])
        return first[1:], second[1:]

    def test_concurrent_different_jobs_can_reserve_the_same_rider_only_once(self):
        other_job = create_job(self.customer, self.rider, self.now)
        first, second = self.race(other_job)
        reservation = RiderReservation.objects.get()

        self.assertCountEqual((first, second), ((None, reservation.pk), ("rider_already_reserved", None)))
        self.assertIn(reservation.dispatch_job_id, (self.job.pk, other_job.pk))
        self.rider.refresh_from_db()
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.RESERVED)

    def test_concurrent_same_job_and_rider_share_one_reservation(self):
        first, second = self.race(self.job)
        reservation = RiderReservation.objects.get()

        self.assertEqual(first, (None, reservation.pk))
        self.assertEqual(second, (None, reservation.pk))
        self.assertEqual(reservation.dispatch_job_id, self.job.pk)
