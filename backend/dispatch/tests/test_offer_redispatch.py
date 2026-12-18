from datetime import timedelta
from unittest.mock import Mock, patch

from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from dispatch.engine import DispatchEngine
from dispatch.models import DeliveryOffer, DispatchJob, RiderReservation
from dispatch.offer_expiry import process_expired_offers
from dispatch.offer_lifecycle import reject_offer
from dispatch.rider_search import RiderRankingService
from dispatch.services import redispatch_excluded_rider_ids, retry_dispatch_job
from orders.services import create_order
from tracking.models import LatestRiderLocation
from tracking.routing import RouteResult

from .test_reservation_service import ORDER_DATA, create_rider


@override_settings(
    TRACKPULSE_ENABLE_DISPATCH_OFFERS=True,
    TRACKPULSE_DISPATCH_LEASE_SECONDS=60,
    TRACKPULSE_DISPATCH_DEADLINE_SECONDS=120,
    TRACKPULSE_DISPATCH_RETRY_SECONDS=15,
    TRACKPULSE_RIDER_RESERVATION_SECONDS=30,
    TRACKPULSE_GPS_FRESHNESS_SECONDS=15,
    TRACKPULSE_MAX_SHORTLISTED_RIDERS=1,
)
class OfferRedispatchTests(TestCase):
    def setUp(self):
        self.start = timezone.now()
        self.customer = User.objects.create_user(username="redispatch-customer")
        self.first = create_rider("redispatch-rider-one", self.start)
        self.second = create_rider("redispatch-rider-two", self.start)
        with patch("django.utils.timezone.now", return_value=self.start):
            self.job = create_order(self.customer, ORDER_DATA).delivery.dispatch_jobs.get()
        router = Mock()
        router.route.return_value = RouteResult(distance_m=1000, duration_seconds=100)
        self.engine = DispatchEngine(RiderRankingService(router=router))

    def run_at(self, moment):
        LatestRiderLocation.objects.filter(rider_id__in=(self.first.pk, self.second.pk)).update(recorded_at=moment)
        with patch("django.utils.timezone.now", return_value=moment):
            return self.engine.process_next()

    def reject_first_offer(self):
        self.assertTrue(self.run_at(self.start))
        offer = DeliveryOffer.objects.get()
        self.assertEqual(offer.reservation.rider_id, self.first.pk)
        with patch("django.utils.timezone.now", return_value=self.start + timedelta(seconds=1)):
            reject_offer(offer.pk, rider_id=self.first.pk)
        self.job.refresh_from_db()
        return offer

    def test_rejected_rider_is_excluded_before_shortlist_limit_can_hide_next_rider(self):
        first_offer = self.reject_first_offer()
        self.assertTrue(self.run_at(self.job.next_retry_at))
        next_offer = DeliveryOffer.objects.get(status=DeliveryOffer.Status.PENDING)

        self.assertEqual(next_offer.reservation.rider_id, self.second.pk)
        self.assertEqual(next_offer.reservation.dispatch_job_id, self.job.pk)
        first_offer.refresh_from_db()
        self.assertEqual(first_offer.status, DeliveryOffer.Status.REJECTED)
        self.assertEqual(self.job.attempts.count(), 2)

    def test_expired_and_rejected_riders_stay_excluded_until_dispatcher_restarts_cycle(self):
        self.reject_first_offer()
        deadline = self.job.deadline_at
        self.assertTrue(self.run_at(self.job.next_retry_at))
        next_offer = DeliveryOffer.objects.get(status=DeliveryOffer.Status.PENDING)
        with patch("django.utils.timezone.now", return_value=next_offer.expires_at):
            self.assertEqual(process_expired_offers(), 1)
        self.job.refresh_from_db()
        self.assertEqual(redispatch_excluded_rider_ids(self.job.pk), (self.first.pk, self.second.pk))
        self.assertEqual(self.job.deadline_at, deadline)

        self.assertTrue(self.run_at(self.job.next_retry_at))
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, DispatchJob.Status.RETRY_SCHEDULED)
        self.assertFalse(self.run_at(deadline))
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, DispatchJob.Status.ESCALATED)
        self.assertEqual(DeliveryOffer.objects.count(), 2)

        dispatcher = User.objects.create_user(username="redispatch-dispatcher", role=User.Role.DISPATCHER)
        with patch("django.utils.timezone.now", return_value=deadline):
            retry_dispatch_job(self.job.pk, actor=dispatcher, reason="Restart dispatch cycle")
        self.assertEqual(redispatch_excluded_rider_ids(self.job.pk), ())
        self.assertTrue(self.run_at(deadline))
        fresh_offer = DeliveryOffer.objects.get(status=DeliveryOffer.Status.PENDING)
        self.assertEqual(fresh_offer.reservation.rider_id, self.first.pk)
        self.assertEqual(DeliveryOffer.objects.count(), 3)

    def test_stale_claim_cannot_create_offer_even_when_feature_is_enabled(self):
        with patch("django.utils.timezone.now", return_value=self.start):
            stale = self.engine.scheduler.claim_next()
        takeover_time = self.start + timedelta(seconds=61)
        current = self.engine.scheduler.claim_next(now=takeover_time)
        self.assertNotEqual(stale.token, current.token)
        LatestRiderLocation.objects.filter(rider__in=(self.first, self.second)).update(recorded_at=takeover_time)
        with patch("django.utils.timezone.now", return_value=takeover_time):
            self.assertFalse(self.engine.process_claim(stale))
        self.job.refresh_from_db()
        self.assertEqual(self.job.claim_token, current.token)
        self.assertFalse(DeliveryOffer.objects.exists())
        self.assertFalse(RiderReservation.objects.exists())
