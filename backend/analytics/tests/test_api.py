from datetime import date, datetime, timedelta
from uuid import uuid4

from django.test import TestCase, override_settings
from django.utils import timezone

from analytics import selectors
from analytics.models import DailyAnalytics
from dispatch.models import DeliveryOffer, DispatchJob, RiderReservation
from events.models import OutboxEvent, ProcessedEvent
from orders.models import Delivery, Order
from orders.tests.test_delivery_integration import LIFECYCLE_SETTINGS, DeliveryScenario

DAY = date(2026, 12, 10)


def at(hour, minute=0, day=DAY):
    """A moment in local time."""
    return timezone.make_aware(datetime(day.year, day.month, day.day, hour, minute))


@override_settings(**LIFECYCLE_SETTINGS)
class AnalyticsTests(DeliveryScenario, TestCase):
    def history(self, placed, *, assigned=None, delivered=None, cancelled=None, rider=None):
        """Place an order through the API and then move it into the past."""
        delivery = self.place_delivery()
        Order.objects.filter(pk=delivery.order_id).update(created_at=placed)
        status = "DELIVERED" if delivered else "CANCELLED" if cancelled else "ASSIGNED" if assigned else "PLACED"
        Delivery.objects.filter(pk=delivery.pk).update(
            status=status, assigned_at=assigned, delivered_at=delivered, cancelled_at=cancelled,
            assigned_rider=(rider or self.rider) if assigned else None,
        )
        DispatchJob.objects.filter(delivery=delivery).update(
            created_at=placed, next_retry_at=placed, deadline_at=placed + timedelta(days=1),
        )
        return delivery

    def day(self, when=DAY):
        report = selectors.daily(DAY - timedelta(days=1), DAY + timedelta(days=1))
        return next(day for day in report["days"] if day["date"] == when)

    def test_times_are_returned_as_sums_with_their_counts(self):
        self.history(at(9), assigned=at(9, 2), delivered=at(9, 22))
        self.history(at(10), assigned=at(10, 4), delivered=at(11, 4), rider=self.other_rider)
        day = self.day()
        self.assertEqual((day["delivery_seconds"], day["delivery_count"]), (80 * 60, 2))
        self.assertEqual((day["dispatch_seconds"], day["dispatch_count"]), (6 * 60, 2))

    def test_success_belongs_to_the_day_the_order_was_placed(self):
        self.history(at(23, 50), assigned=at(23, 55), delivered=at(0, 20, DAY + timedelta(days=1)))
        self.history(at(12), cancelled=at(13))
        self.history(at(14))
        day, next_day = self.day(), self.day(DAY + timedelta(days=1))
        self.assertEqual((day["cohort_orders"], day["cohort_delivered"], day["cohort_closed"]), (3, 1, 2))
        self.assertEqual((next_day["cohort_orders"], next_day["delivery_count"]), (0, 1))

    def test_days_follow_the_local_calendar_and_have_no_gaps(self):
        # Half past midnight in Karachi is still the evening before in UTC.
        self.history(at(0, 30))
        report = selectors.daily(DAY - timedelta(days=3), DAY)
        self.assertEqual([day["date"] for day in report["days"]], [DAY - timedelta(days=n) for n in (3, 2, 1, 0)])
        self.assertEqual([day["cohort_orders"] for day in report["days"]], [0, 0, 0, 1])
        self.assertEqual(report["statuses"]["PLACED"], 1)

    def test_order_totals_come_from_the_kafka_consumer(self):
        DailyAnalytics.objects.create(date=DAY, total_orders=7, completed_deliveries=5, cancelled_orders=1, assigned_deliveries=6)
        day = self.day()
        self.assertEqual((day["orders"], day["completed"], day["cancelled"], day["assignments"]), (7, 5, 1, 6))

    def test_retries_and_escalations_are_counted_per_job(self):
        delivery = self.history(at(9))
        DispatchJob.objects.filter(delivery=delivery).update(status="ESCALATED", attempt_count=4, next_retry_at=None)
        day = self.day()
        self.assertEqual((day["jobs"], day["jobs_assigned"], day["retries"], day["escalations"]), (1, 0, 3, 1))

    def test_rider_figures_cover_deliveries_and_answers(self):
        delivery = self.history(at(9), assigned=at(9, 5), delivered=at(9, 35))
        job = DispatchJob.objects.get(delivery=delivery)
        for status, responded in (("ACCEPTED", at(9, 1)), ("REJECTED", at(9, 1)), ("EXPIRED", None)):
            reservation = RiderReservation.objects.create(
                rider=self.rider, dispatch_job=job, status="RELEASED", reserved_at=at(9), expires_at=at(9, 2), released_at=at(9, 1),
            )
            DeliveryOffer.objects.create(
                reservation=reservation, status=status, pickup_distance_km=1, estimated_duration_seconds=60,
                offered_at=at(9), expires_at=at(9, 2), responded_at=responded,
            )
        riders = {rider["rider_id"]: rider for rider in selectors.rider_performance(DAY, DAY)}
        mine = riders[self.rider.pk]
        self.assertEqual((mine["completed"], mine["delivery_seconds"]), (1, 1800))
        self.assertEqual(mine["offers"], {"accepted": 1, "rejected": 1, "expired": 1, "cancelled": 0, "pending": 0})
        self.assertEqual(riders[self.other_rider.pk]["completed"], 0)

        own = self.get("rider", f"/api/riders/me/performance/?start={DAY}&end={DAY}").json()
        self.assertEqual((own["performance"]["rider_id"], own["days"]), (self.rider.pk, [{"date": str(DAY), "completed": 1}]))
        self.assert_error(self.get("customer", "/api/riders/me/performance/"), 403)

    def test_overview_shows_the_current_state(self):
        self.assigned_delivery()
        self.place_delivery("other_customer")
        overview = self.get("dispatcher", "/api/analytics/overview/").json()
        self.assertEqual((overview["orders"]["total"], overview["orders"]["active"]), (2, 2))
        self.assertEqual(overview["orders"]["by_status"]["ASSIGNED"], 1)
        self.assertEqual(overview["riders"], {"available": 1, "reserved": 0, "busy": 1, "offline": 0})
        self.assertEqual((overview["jobs"]["ASSIGNED"], overview["jobs"]["PENDING"]), (1, 1))
        self.assertEqual(overview["dispatch_time"]["count"], 1)

    def test_pages_can_tell_how_far_the_consumer_is_behind(self):
        self.place_delivery()
        self.assertEqual(selectors.overview()["pipeline"], {"pending_events": 1, "last_processed_at": None})
        event = OutboxEvent.objects.get()
        ProcessedEvent.objects.create(
            consumer_group="trackpulse-analytics-v1", event_id=event.event_id, topic="order-events", partition=0, offset=0,
        )
        pipeline = selectors.overview()["pipeline"]
        self.assertEqual(pipeline["pending_events"], 0)
        self.assertIsNotNone(pipeline["last_processed_at"])

    def test_activity_groups_orders_by_local_weekday_and_hour(self):
        self.history(at(0, 30))
        self.history(at(0, 45))
        self.assertEqual(
            selectors.order_activity(DAY, DAY), [{"weekday": DAY.isoweekday(), "hour": 0, "orders": 2}],
        )

    def test_only_staff_may_read_and_periods_are_checked(self):
        for name in ("overview", "daily", "riders", "activity"):
            url = f"/api/analytics/{name}/"
            with self.subTest(name=name):
                self.assertEqual(self.get("dispatcher", url).status_code, 200)
                self.assert_error(self.get("customer", url), 403)
                self.assert_error(self.get("rider", url), 403)
                self.assert_error(self.client.get(url), 401)
        for query in ("start=2026-12-10&end=2026-12-01", "start=2020-01-01&end=2026-12-01", "start=yesterday"):
            with self.subTest(query=query):
                self.assert_error(self.get("dispatcher", f"/api/analytics/daily/?{query}"), 400)
        self.assertEqual(len(self.get("dispatcher", "/api/analytics/daily/").json()["days"]), 30)

    def test_unknown_event_ids_do_not_hide_waiting_events(self):
        ProcessedEvent.objects.create(
            consumer_group="trackpulse-tracking-v1", event_id=uuid4(), topic="order-events", partition=0, offset=0,
        )
        self.place_delivery()
        self.assertEqual(selectors.overview()["pipeline"]["pending_events"], 1)
