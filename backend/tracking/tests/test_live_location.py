"""Follows GPS readings from their Kafka event to Redis and PostgreSQL."""
import json
from datetime import timedelta
from unittest.mock import patch

from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import RiderProfile, User
from core import redis_client
from core.test_runner import redis_down
from events.consumer_groups import CONSUMER_GROUPS
from events.errors import DependencyUnavailable
from events.factory import build_rider_location_updated_event
from events.idempotency import Outcome, process_once
from events.models import OutboxEvent, ProcessedEvent
from events.schemas import parse_event
from tracking.location_store import latest_positions
from tracking.models import LatestRiderLocation, RiderLocation
from tracking.positions import RiderPosition
from tracking.services import persist_position


@override_settings(TRACKPULSE_LOCATION_HISTORY_SECONDS=30, TRACKPULSE_LOCATION_CACHE_SECONDS=60)
class LiveLocationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user = User.objects.create_user(username="live_rider", email="live@example.test", role=User.Role.RIDER)
        cls.rider = RiderProfile.objects.create(user=user)
        cls.start = timezone.now()

    def reading(self, seconds):
        at = self.start + timedelta(seconds=seconds)
        return RiderPosition(self.rider.pk, 32.0 + seconds / 1000, 74.1945, recorded_at=at, received_at=at)

    def track(self, seconds):
        """Handle a reading the way the tracking consumer does after reading it from Kafka."""
        message = json.dumps(build_rider_location_updated_event(self.reading(seconds)).to_dict())
        group = CONSUMER_GROUPS["trackpulse-tracking-v1"]
        return process_once(group, parse_event(message), topic="location-events", partition=0, offset=0)

    def latest(self):
        return latest_positions([self.rider.pk]).get(self.rider.pk)

    def history(self):
        times = RiderLocation.objects.order_by("recorded_at").values_list("recorded_at", flat=True)
        return [round((time - self.start).total_seconds()) for time in times]

    def test_only_a_newer_reading_replaces_the_position(self):
        for seconds, outcome, newest in (
            (1, Outcome.HANDLED, 1), (2, Outcome.HANDLED, 2), (3, Outcome.HANDLED, 3),
            (1, Outcome.STALE, 3), (3, Outcome.DUPLICATE, 3), (4, Outcome.HANDLED, 4),
        ):
            with self.subTest(seconds=seconds, outcome=outcome):
                self.assertEqual(self.track(seconds), outcome)
                self.assertEqual(self.latest(), self.reading(newest))

        redis = redis_client.get_redis()
        self.assertEqual(redis.keys("*"), [f"rider:{self.rider.pk}:location"])
        self.assertEqual(redis.ttl(f"rider:{self.rider.pk}:location"), 60)

    def test_a_hundred_readings_leave_one_redis_key_and_ten_history_rows(self):
        for number in range(100):
            self.track(number * 3)
        self.assertEqual(self.latest(), self.reading(297))
        self.assertEqual(self.history(), list(range(0, 300, 30)))
        self.assertEqual(LatestRiderLocation.objects.get().recorded_at, self.reading(270).recorded_at)
        self.assertFalse(OutboxEvent.objects.exists() or ProcessedEvent.objects.exists())

    @override_settings(TRACKPULSE_LOCATION_HISTORY_SECONDS=0)
    def test_every_reading_can_be_stored(self):
        for seconds in (0, 3, 3, 6):
            self.track(seconds)
        self.assertEqual(self.history(), [0, 3, 6])

    def test_crash_between_redis_and_postgresql_does_not_lose_the_sample(self):
        for step, seconds in (("persist_position", 0), ("mark_persisted", 30)):
            with self.subTest(step=step):
                with patch(f"tracking.handlers.{step}", side_effect=SystemExit), self.assertRaises(SystemExit):
                    self.track(seconds)
                # The offset was not committed, so Kafka delivers the reading again.
                self.assertEqual(self.track(seconds), Outcome.DUPLICATE)
        self.assertEqual(self.history(), [0, 30])

    def test_lost_redis_data_is_rebuilt_from_the_last_sample_and_the_next_reading(self):
        self.track(0)
        self.track(3)
        redis_client.get_redis().flushall()
        self.assertEqual(self.latest(), self.reading(0))
        self.assertEqual(self.track(6), Outcome.HANDLED)
        self.assertEqual(self.latest(), self.reading(6))
        self.assertEqual(self.history(), [0, 6])

    def test_redis_outage_stops_the_consumer_but_not_the_readers(self):
        self.track(0)
        with redis_down():
            with self.assertRaises(DependencyUnavailable):
                self.track(30)
            with self.assertLogs("tracking", "WARNING"):
                self.assertEqual(self.latest(), self.reading(0))
        self.assertEqual(self.history(), [0])

    def test_reading_of_a_deleted_rider_does_not_hold_up_the_consumer(self):
        User.objects.filter(pk=self.rider.user_id).delete()
        self.assertEqual(self.track(0), Outcome.HANDLED)
        # The database checks foreign keys at the end of a transaction. Here it has to check them now.
        connection.check_constraints()
        self.assertEqual(self.history(), [])

    def test_late_sample_is_kept_as_history_without_replacing_the_latest(self):
        for seconds in (60, 60, 30):
            persist_position(self.reading(seconds))
        self.assertEqual(self.history(), [30, 60])
        self.assertEqual(LatestRiderLocation.objects.get().recorded_at, self.reading(60).recorded_at)
        self.rider.refresh_from_db()
        self.assertEqual(self.rider.last_seen_at, self.reading(60).received_at)
