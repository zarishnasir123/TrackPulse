from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from threading import Barrier, Event, local
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.db import connection, connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from accounts.models import RiderProfile, User
from dispatch.models import DeliveryOffer, DispatchJob, RiderReservation
from dispatch.offer_expiry import process_expired_offers
from dispatch.offer_lifecycle import OfferConflict, OfferNotFound, accept_offer, reject_offer
from dispatch.offer_service import create_dispatch_offer
from dispatch.reservation_service import reserve_rider
from orders.models import Delivery, DeliveryStatusHistory
from orders.services import cancel_order
from tracking.models import LatestRiderLocation

from .test_offer_service import OFFER_DATA
from .test_reservation_service import RESERVATION_SETTINGS, create_delivery, create_job, create_rider


LIFECYCLE_SETTINGS = {**RESERVATION_SETTINGS, "TRACKPULSE_DISPATCH_RETRY_SECONDS": 15}


def create_offer(job, rider, now):
    with patch("django.utils.timezone.now", return_value=now):
        return create_dispatch_offer(job.pk, rider.pk, **OFFER_DATA)


class OfferStateAssertions:
    def assert_assignment(self, *, responded_at):
        self.offer.refresh_from_db()
        self.job.refresh_from_db()
        self.rider.refresh_from_db()
        reservation = self.offer.reservation
        delivery = self.job.delivery

        self.assertEqual(self.offer.status, DeliveryOffer.Status.ACCEPTED)
        self.assertEqual(self.offer.responded_at, responded_at)
        self.assertEqual(self.job.status, DispatchJob.Status.ASSIGNED)
        self.assertEqual(self.job.deadline_at, self.original_deadline)
        self.assertIsNone(self.job.next_retry_at)
        self.assertIsNone(self.job.claim_token)
        self.assertIsNone(self.job.lease_expires_at)
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.BUSY)
        self.assertEqual(reservation.status, RiderReservation.Status.CONSUMED)
        self.assertEqual(reservation.released_at, responded_at)
        self.assertEqual(delivery.status, Delivery.Status.ASSIGNED)
        self.assertEqual(delivery.assigned_at, responded_at)
        self.assertEqual(delivery.assigned_rider_id, self.rider.pk)
        history = delivery.status_history.get(new_status=Delivery.Status.ASSIGNED)
        self.assertEqual(history.previous_status, Delivery.Status.PLACED)
        self.assertEqual(history.source, DeliveryStatusHistory.Source.RIDER)
        self.assertEqual(history.created_at, delivery.assigned_at)
        self.assertEqual(history.actor_id, self.rider.user_id)

    def assert_unassigned_delivery(self):
        delivery = Delivery.objects.get(pk=self.job.delivery_id)
        self.assertEqual(delivery.status, Delivery.Status.PLACED)
        self.assertIsNone(delivery.assigned_at)
        self.assertIsNone(delivery.assigned_rider_id)
        self.assertFalse(delivery.status_history.filter(new_status=Delivery.Status.ASSIGNED).exists())

    def assert_pending_offer(self):
        self.offer.refresh_from_db()
        self.job.refresh_from_db()
        self.rider.refresh_from_db()
        self.assertEqual(self.offer.status, DeliveryOffer.Status.PENDING)
        self.assertIsNone(self.offer.responded_at)
        self.assertEqual(self.offer.reservation.status, RiderReservation.Status.ACTIVE)
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.RESERVED)
        self.assertEqual(self.job.status, DispatchJob.Status.WAITING_FOR_RESPONSE)
        self.assert_unassigned_delivery()


@override_settings(**LIFECYCLE_SETTINGS)
class OfferLifecycleTests(OfferStateAssertions, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.now = timezone.now().replace(microsecond=0)
        cls.customer = User.objects.create_user(username="lifecycle-customer", role=User.Role.CUSTOMER)
        cls.rider = create_rider("lifecycle-rider", cls.now)
        cls.other_rider = create_rider("lifecycle-other-rider", cls.now)
        cls.job = create_job(cls.customer, cls.rider, cls.now)
        cls.original_deadline = cls.job.deadline_at
        cls.offer = create_offer(cls.job, cls.rider, cls.now)

    def accept(self, *, now=None, offer_id=None, rider_id=None):
        with patch("django.utils.timezone.now", return_value=now or self.now + timedelta(seconds=2)):
            return accept_offer(offer_id or self.offer.pk, rider_id=rider_id or self.rider.pk)

    def reject(self, *, now=None, reason="", rider_id=None):
        with patch("django.utils.timezone.now", return_value=now or self.now + timedelta(seconds=2)):
            return reject_offer(self.offer.pk, rider_id=rider_id or self.rider.pk, reason=reason)

    def test_accept_assigns_rider_and_writes_one_status_transition_even_on_late_retry(self):
        accepted_at = self.now + timedelta(seconds=2)
        first = self.accept(now=accepted_at)
        repeated = self.accept(now=self.original_deadline + timedelta(seconds=1))

        self.assertEqual(first.pk, self.offer.pk)
        self.assertEqual(repeated.pk, self.offer.pk)
        self.assert_assignment(responded_at=accepted_at)

    def test_accept_and_reject_hide_another_riders_offer(self):
        with self.assertRaises(OfferNotFound):
            self.accept(rider_id=self.other_rider.pk)
        with self.assertRaises(OfferNotFound):
            self.reject(rider_id=self.other_rider.pk)
        with self.assertRaises(OfferNotFound):
            self.accept(offer_id=uuid4())
        self.assert_pending_offer()

    def test_expired_pending_offer_cannot_be_accepted_before_worker_runs(self):
        with self.assertRaises(OfferConflict) as caught:
            self.accept(now=self.offer.expires_at)

        self.assertEqual(caught.exception.code, "offer_expired")

        self.assert_unassigned_delivery()
        self.offer.refresh_from_db()
        self.assertIsNone(self.offer.responded_at)

    def test_inactive_or_busy_rider_cannot_accept(self):
        with self.subTest("Inactive account"):
            User.objects.filter(pk=self.rider.user_id).update(is_active=False)
            with self.assertRaises(OfferConflict):
                self.accept()
            User.objects.filter(pk=self.rider.user_id).update(is_active=True)
        with self.subTest("Other active delivery"):
            create_delivery(
                self.customer, assigned_rider=self.rider, assigned_at=self.now, status=Delivery.Status.ASSIGNED,
            )
            with self.assertRaises(OfferConflict):
                self.accept()
        self.assert_unassigned_delivery()

    def test_acceptance_rolls_back_if_the_rider_loses_eligibility_during_the_write(self):
        original_save = Delivery.save

        def deactivate_after_assignment(delivery, *args, **kwargs):
            original_save(delivery, *args, **kwargs)
            User.objects.filter(pk=self.rider.user_id).update(is_active=False)

        with patch.object(Delivery, "save", autospec=True, side_effect=deactivate_after_assignment):
            with self.assertRaises(OfferConflict) as caught:
                self.accept()

        self.assertEqual(caught.exception.code, "rider_not_eligible")
        self.assert_pending_offer()
        self.assertTrue(User.objects.get(pk=self.rider.user_id).is_active)

    def test_acceptance_rolls_back_when_writing_delivery_history_fails(self):
        with patch.object(
            DeliveryStatusHistory, "save", autospec=True, side_effect=RuntimeError("Synthetic history failure"),
        ) as save:
            with self.assertRaisesMessage(RuntimeError, "Synthetic history failure"):
                self.accept()
        save.assert_called_once()
        self.assert_pending_offer()

    def test_reject_releases_rider_and_schedules_retry_once(self):
        rejected_at = self.now + timedelta(seconds=2)
        first = self.reject(now=rejected_at, reason="Pickup too far")
        repeated = self.reject(now=rejected_at + timedelta(seconds=8), reason="Different reason")

        self.assertEqual(first.pk, self.offer.pk)
        self.assertEqual(repeated.pk, self.offer.pk)
        self.offer.refresh_from_db()
        self.job.refresh_from_db()
        self.rider.refresh_from_db()

        self.assertEqual(self.offer.status, DeliveryOffer.Status.REJECTED)
        self.assertEqual(self.offer.rejection_reason, "Pickup too far")
        self.assertEqual(self.offer.responded_at, rejected_at)
        self.assertEqual(self.offer.reservation.status, RiderReservation.Status.RELEASED)
        self.assertEqual(self.offer.reservation.released_at, rejected_at)
        self.assertEqual(self.offer.reservation.release_reason, "RIDER_REJECTED")
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.AVAILABLE)
        self.assertEqual(self.job.status, DispatchJob.Status.RETRY_SCHEDULED)
        self.assertEqual(self.job.next_retry_at, rejected_at + timedelta(seconds=15))
        self.assertEqual(self.job.deadline_at, self.original_deadline)
        self.assert_unassigned_delivery()

        with self.assertRaises(OfferConflict):
            self.accept(now=rejected_at + timedelta(seconds=1))

    def test_offline_rider_releases_hold_without_going_online(self):
        RiderProfile.objects.filter(pk=self.rider.pk).update(is_online=False)
        with patch("django.utils.timezone.now", return_value=self.now + timedelta(seconds=1)):
            reject_offer(str(self.offer.pk), rider_id=self.rider.pk)
        self.rider.refresh_from_db()
        self.assertFalse(self.rider.is_online)
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.AVAILABLE)

    def test_customer_cancellation_finalizes_pending_offer_and_preserves_history(self):
        cancelled_at = self.now + timedelta(seconds=2)
        order_id = self.job.delivery.order_id

        with patch("django.utils.timezone.now", return_value=cancelled_at):
            cancel_order(self.customer, order_id)

        self.offer.refresh_from_db()
        self.job.refresh_from_db()
        self.rider.refresh_from_db()
        self.assertEqual(self.offer.status, DeliveryOffer.Status.CANCELLED)
        self.assertIsNone(self.offer.responded_at)
        self.assertEqual(self.offer.reservation.status, RiderReservation.Status.RELEASED)
        self.assertEqual(self.offer.reservation.released_at, cancelled_at)
        self.assertEqual(self.offer.reservation.release_reason, "DELIVERY_CANCELLED")
        self.assertEqual(self.job.status, DispatchJob.Status.CANCELLED)
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.AVAILABLE)
        delivery = self.job.delivery
        self.assertEqual(delivery.status, Delivery.Status.CANCELLED)
        self.assertEqual(delivery.cancelled_at, cancelled_at)
        history = delivery.status_history.get(new_status=Delivery.Status.CANCELLED)
        self.assertEqual(history.previous_status, Delivery.Status.PLACED)
        self.assertEqual(history.actor_id, self.customer.pk)
        self.assertEqual(self.job.attempts.count(), 1)
        with self.assertRaises(OfferConflict):
            self.accept()


    def test_customer_cancellation_rolls_back_when_writing_delivery_history_fails(self):
        with patch.object(
            DeliveryStatusHistory, "save", autospec=True, side_effect=RuntimeError("Synthetic cancellation failure"),
        ):
            with self.assertRaisesMessage(RuntimeError, "Synthetic cancellation failure"):
                cancel_order(self.customer, self.job.delivery.order_id)
        self.assert_pending_offer()


@override_settings(**LIFECYCLE_SETTINGS)
class OfferExpiryTests(OfferStateAssertions, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.now = timezone.now().replace(microsecond=0)
        cls.customer = User.objects.create_user(username="expiry-customer", role=User.Role.CUSTOMER)
        cls.rider = create_rider("expiry-rider", cls.now)
        cls.job = create_job(cls.customer, cls.rider, cls.now)
        cls.original_deadline = cls.job.deadline_at
        cls.offer = create_offer(cls.job, cls.rider, cls.now)

    def process(self, at):
        with patch("django.utils.timezone.now", return_value=at):
            return process_expired_offers()

    def test_processor_leaves_live_offer_pending(self):
        self.assertEqual(self.process(self.offer.expires_at - timedelta(microseconds=1)), 0)
        self.assert_pending_offer()

    def test_exact_expiry_releases_rider_and_schedules_one_retry(self):
        expiry = self.offer.expires_at
        self.assertEqual(self.process(expiry), 1)
        self.assertEqual(self.process(expiry + timedelta(seconds=1)), 0)

        self.offer.refresh_from_db()
        self.job.refresh_from_db()
        self.rider.refresh_from_db()
        self.assertEqual(self.offer.status, DeliveryOffer.Status.EXPIRED)
        self.assertIsNone(self.offer.responded_at)
        self.assertEqual(self.offer.reservation.status, RiderReservation.Status.EXPIRED)
        self.assertEqual(self.offer.reservation.released_at, expiry)
        self.assertEqual(self.offer.reservation.release_reason, "OFFER_EXPIRED")
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.AVAILABLE)
        self.assertEqual(self.job.status, DispatchJob.Status.RETRY_SCHEDULED)
        self.assertEqual(self.job.deadline_at, self.original_deadline)
        self.assertEqual(self.job.next_retry_at, expiry + timedelta(seconds=15))
        self.assertEqual(self.job.attempts.count(), 1)
        self.assert_unassigned_delivery()

    def test_expiry_at_original_deadline_escalates(self):
        self.assertEqual(self.process(self.original_deadline), 1)

        self.job.refresh_from_db()
        self.offer.refresh_from_db()
        self.assertEqual(self.offer.status, DeliveryOffer.Status.EXPIRED)
        self.assertEqual(self.job.status, DispatchJob.Status.ESCALATED)
        self.assertEqual(self.job.deadline_at, self.original_deadline)
        self.assertIsNone(self.job.next_retry_at)
        self.assert_unassigned_delivery()

    def test_expiry_recovers_abandoned_reservation_without_creating_offer(self):
        orphan_rider = create_rider("orphan-rider", self.now)
        orphan_job = create_job(self.customer, orphan_rider, self.now)
        with patch("django.utils.timezone.now", return_value=self.now):
            reservation = reserve_rider(orphan_job.pk, orphan_rider.pk)

        self.assertEqual(self.process(reservation.expires_at), 2)

        reservation.refresh_from_db()
        orphan_job.refresh_from_db()
        orphan_rider.refresh_from_db()
        self.assertEqual(reservation.status, RiderReservation.Status.EXPIRED)
        self.assertEqual(orphan_rider.availability_status, RiderProfile.AvailabilityStatus.AVAILABLE)
        self.assertEqual(orphan_job.status, DispatchJob.Status.RETRY_SCHEDULED)
        self.assertFalse(DeliveryOffer.objects.filter(reservation=reservation).exists())

    def test_expiring_an_old_pending_offer_preserves_a_newer_active_hold(self):
        RiderReservation.objects.filter(pk=self.offer.reservation_id).update(
            status=RiderReservation.Status.RELEASED, released_at=self.now,
        )
        replacement_started = self.now + timedelta(seconds=10)
        replacement_expiry = self.offer.expires_at + timedelta(seconds=10)
        reservation = RiderReservation.objects.create(
            dispatch_job=self.job, rider=self.rider,
            reserved_at=replacement_started, expires_at=replacement_expiry,
        )
        replacement_offer = DeliveryOffer.objects.create(
            reservation=reservation, offered_at=replacement_started,
            expires_at=replacement_expiry, **OFFER_DATA,
        )

        self.assertEqual(self.process(self.offer.expires_at), 1)

        self.offer.refresh_from_db()
        replacement_offer.refresh_from_db()
        self.job.refresh_from_db()
        self.assertEqual(self.offer.status, DeliveryOffer.Status.EXPIRED)
        self.assertEqual(replacement_offer.status, DeliveryOffer.Status.PENDING)
        self.assertEqual(replacement_offer.reservation.status, RiderReservation.Status.ACTIVE)
        self.assertEqual(self.job.status, DispatchJob.Status.WAITING_FOR_RESPONSE)

    def test_expiry_once_command_uses_processor(self):
        with patch("django.utils.timezone.now", return_value=self.offer.expires_at):
            call_command("run_offer_expiry_worker", "--once", stdout=StringIO())

        self.offer.refresh_from_db()
        self.assertEqual(self.offer.status, DeliveryOffer.Status.EXPIRED)


@skipUnless(connection.vendor == "postgresql", "Offer lifecycle concurrency uses PostgreSQL row locks.")
@override_settings(**LIFECYCLE_SETTINGS)
class OfferLifecycleConcurrencyTests(OfferStateAssertions, TransactionTestCase):
    def setUp(self):
        self.now = timezone.now().replace(microsecond=0)
        self.customer = User.objects.create_user(username="lifecycle-race-customer", role=User.Role.CUSTOMER)
        self.rider = create_rider("lifecycle-race-rider", self.now)
        self.job = create_job(self.customer, self.rider, self.now)
        self.original_deadline = self.job.deadline_at
        self.offer = create_offer(self.job, self.rider, self.now)
        LatestRiderLocation.objects.filter(rider=self.rider).update(
            recorded_at=self.offer.expires_at - timedelta(seconds=5),
        )
        self.clock = local()
        patcher = patch("django.utils.timezone.now", side_effect=lambda: self.clock.time)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.clock.time = self.offer.expires_at

    def run_with_connection(self, when, operation):
        self.clock.time = when
        try:
            with connections["default"].cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")
                cursor.execute("SELECT pg_backend_pid()")
                pid = cursor.fetchone()[0]
            try:
                return pid, operation()
            except OfferConflict as exc:
                return pid, exc.code
        finally:
            connections.close_all()

    def accept(self):
        return accept_offer(self.offer.pk, rider_id=self.rider.pk).pk

    def run_simultaneously(self, when, operation):
        barrier = Barrier(2)

        def synchronized_operation():
            barrier.wait(timeout=5)
            return operation()

        with ThreadPoolExecutor(max_workers=2) as executor:
            calls = [executor.submit(self.run_with_connection, when, synchronized_operation) for _ in range(2)]
            first, second = [call.result(timeout=12) for call in calls]
        self.assertNotEqual(first[0], second[0])
        return first[1], second[1]

    def race_with_open_transaction(self, first_at, first_operation, second_at, second_operation):
        first_written = Event()
        finish_first_transaction = Event()
        second_reached_lock_or_completed = Event()

        def hold_first_transaction():
            with transaction.atomic():
                result = first_operation()
                first_written.set()
                if not finish_first_transaction.wait(timeout=7):
                    raise TimeoutError("Did not release the first transaction.")
            return result

        def observe_second_transaction():
            def observe_sql(execute, sql, params, many, context):
                if "FOR UPDATE" in sql.upper():
                    second_reached_lock_or_completed.set()
                return execute(sql, params, many, context)

            try:
                with connections["default"].execute_wrapper(observe_sql):
                    return second_operation()
            finally:
                second_reached_lock_or_completed.set()

        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(self.run_with_connection, first_at, hold_first_transaction)
            try:
                self.assertTrue(first_written.wait(timeout=5), "First operation did not write.")
                second = executor.submit(self.run_with_connection, second_at, observe_second_transaction)
                self.assertTrue(second_reached_lock_or_completed.wait(timeout=5), "Second operation did not reach the transaction.")
            finally:
                finish_first_transaction.set()
            first_result = first.result(timeout=8)
            second_result = second.result(timeout=8)
        self.assertNotEqual(first_result[0], second_result[0])
        return first_result[1], second_result[1]

    def test_two_accept_requests_produce_one_assignment(self):
        accepted_at = self.offer.expires_at - timedelta(seconds=1)
        first, second = self.run_simultaneously(accepted_at, self.accept)

        self.assertEqual(first, self.offer.pk)
        self.assertEqual(second, self.offer.pk)
        self.assert_assignment(responded_at=accepted_at)

    def test_two_expiry_workers_change_offer_only_once(self):
        first, second = self.run_simultaneously(self.offer.expires_at, process_expired_offers)

        self.assertCountEqual((first, second), (1, 0))
        self.offer.refresh_from_db()
        self.job.refresh_from_db()
        self.assertEqual(self.offer.status, DeliveryOffer.Status.EXPIRED)
        self.assertEqual(self.offer.reservation.status, RiderReservation.Status.EXPIRED)
        self.assertEqual(self.job.status, DispatchJob.Status.RETRY_SCHEDULED)
        self.assert_unassigned_delivery()

    def test_acceptance_that_validates_before_expiry_wins(self):
        accepted_at = self.offer.expires_at - timedelta(microseconds=1)
        accepted_id, expired_count = self.race_with_open_transaction(
            accepted_at, self.accept, self.offer.expires_at, process_expired_offers,
        )

        self.assertEqual(accepted_id, self.offer.pk)
        self.assertEqual(expired_count, 0)
        self.assert_assignment(responded_at=accepted_at)

    def test_expiry_that_writes_first_prevents_assignment(self):
        expired_count, accept_result = self.race_with_open_transaction(
            self.offer.expires_at, process_expired_offers, self.offer.expires_at, self.accept,
        )

        self.assertEqual(expired_count, 1)
        self.assertIsInstance(accept_result, str)
        self.offer.refresh_from_db()
        self.assertEqual(self.offer.status, DeliveryOffer.Status.EXPIRED)
        self.assertEqual(self.offer.reservation.status, RiderReservation.Status.EXPIRED)
        self.assert_unassigned_delivery()
