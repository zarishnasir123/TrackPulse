from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import RiderProfile, User
from accounts.tests.test_jwt import PASSWORD, new_client, post_json
from orders.tests.test_delivery_transitions import create_assigned_delivery
from tracking.geofence import ArrivalLocationError, validate_arrival
from tracking.models import LatestRiderLocation, RiderLocation
from tracking.services import report_rider_location


@override_settings(
    TRACKPULSE_GEOFENCE_RADIUS_METERS=100,
    TRACKPULSE_GEOFENCE_MAX_AGE_SECONDS=30,
    TRACKPULSE_GEOFENCE_MAX_ACCURACY_METERS=50,
)
class ArrivalGeofenceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _, _, cls.rider, cls.delivery = create_assigned_delivery("geofence")
        cls.now = timezone.now().replace(microsecond=0)

    def store_latest(self, **custom):
        order = self.delivery.order
        sample = {
            "latitude": Decimal(str(order.pickup_latitude)) + Decimal("0.000300"),
            "longitude": order.pickup_longitude,
            "recorded_at": self.now - timedelta(seconds=3),
            "received_at": self.now - timedelta(seconds=2),
            "accuracy_meters": 15,
        }
        sample.update(custom)
        position, _ = LatestRiderLocation.objects.update_or_create(rider=self.rider, defaults=sample)
        return position

    def verify(self, target="pickup", reading=None):
        return validate_arrival(self.rider, self.delivery, target=target, now=self.now, reading=reading)

    def assert_rejected(self, code, target="pickup", reading=None):
        with self.assertRaises(ArrivalLocationError) as caught:
            self.verify(target, reading)
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def test_in_radius_sample_records_distance_accuracy_and_both_timestamps(self):
        reading = self.store_latest()
        accepted = self.verify()

        self.assertAlmostEqual(accepted.latitude, float(reading.latitude))
        self.assertAlmostEqual(accepted.longitude, float(reading.longitude))
        self.assertGreater(accepted.metadata["distance_meters"], 30)
        self.assertLess(accepted.metadata["distance_meters"], 35)
        self.assertEqual(accepted.metadata["accuracy_meters"], 15)
        self.assertEqual(accepted.metadata["recorded_at"], reading.recorded_at.isoformat())
        self.assertEqual(accepted.metadata["received_at"], reading.received_at.isoformat())

    def test_pickup_and_dropoff_use_different_centres(self):
        self.store_latest()
        self.verify("pickup")
        too_far = self.assert_rejected("outside_dropoff_geofence", "dropoff")
        self.assertGreater(float(too_far.fields["distance_meters"][0]), 100)
        self.assertEqual(too_far.fields["allowed_radius_meters"], ["100"])

        order = self.delivery.order
        self.store_latest(latitude=order.dropoff_latitude, longitude=order.dropoff_longitude)
        self.assertEqual(self.verify("dropoff").metadata["distance_meters"], 0)
        self.assert_rejected("outside_pickup_geofence")

    def test_exact_distance_and_accuracy_boundaries_are_inclusive(self):
        self.store_latest(accuracy_meters=50)
        with patch("tracking.geofence.GeoDistanceService.distance_km", return_value=0.100):
            result = self.verify()
        self.assertEqual(result.metadata["distance_meters"], 100)
        self.assertEqual(result.metadata["accuracy_meters"], 50)

        with patch("tracking.geofence.GeoDistanceService.distance_km", return_value=0.100001):
            self.assert_rejected("outside_pickup_geofence")

    def test_missing_readings_and_missing_accuracy_are_rejected(self):
        self.assert_rejected("gps_location_missing")
        self.store_latest(accuracy_meters=None)
        self.assert_rejected("gps_accuracy_insufficient")

    def test_reported_accuracy_above_limit_is_rejected(self):
        self.store_latest(accuracy_meters=50.001)
        self.assert_rejected("gps_accuracy_insufficient")

    def test_exact_freshness_boundary_passes_and_older_device_or_server_times_fail(self):
        cutoff = self.now - timedelta(seconds=30)
        self.store_latest(recorded_at=cutoff, received_at=cutoff)
        self.verify()
        expired = cutoff - timedelta(microseconds=1)
        self.store_latest(recorded_at=expired, received_at=self.now)
        self.assert_rejected("gps_location_stale")
        self.store_latest(recorded_at=expired, received_at=expired)
        self.assert_rejected("gps_location_stale")

    def test_legacy_future_and_inconsistent_time_records_are_rejected(self):
        before_now = self.now - timedelta(seconds=1)
        after_now = self.now + timedelta(seconds=1)
        for recorded_at, received_at in (
            (before_now, None),
            (after_now, self.now),
            (before_now, after_now),
            (self.now, before_now),
        ):
            with self.subTest(recorded_at=recorded_at, received_at=received_at):
                self.store_latest(recorded_at=recorded_at, received_at=received_at)
                self.assert_rejected("gps_location_invalid")

    def test_rejects_invalid_coordinates_even_if_a_corrupt_reading_is_returned(self):
        invalid = SimpleNamespace(
            latitude=91, longitude=0, recorded_at=self.now, received_at=self.now, accuracy_meters=10,
        )
        with patch("tracking.geofence.latest_positions", return_value={self.rider.pk: invalid}):
            self.assert_rejected("gps_location_invalid")

    def test_reading_sent_with_the_action_counts_instead_of_the_stored_position(self):
        order = self.delivery.order
        reading = {
            "latitude": Decimal(order.dropoff_latitude), "longitude": Decimal(order.dropoff_longitude),
            "recorded_at": self.now - timedelta(seconds=1), "accuracy_meters": 8.0,
        }
        self.store_latest()
        with patch("tracking.geofence.latest_positions") as stored:
            accepted = self.verify("dropoff", reading)
            self.assert_rejected("outside_pickup_geofence", "pickup", reading)
            for changes, code in (
                ({"recorded_at": self.now - timedelta(seconds=31)}, "gps_location_stale"),
                ({"recorded_at": self.now + timedelta(seconds=1)}, "gps_location_invalid"),
                ({"accuracy_meters": None}, "gps_accuracy_insufficient"),
            ):
                with self.subTest(code=code):
                    self.assert_rejected(code, "dropoff", {**reading, **changes})
        stored.assert_not_called()
        self.assertEqual(accepted.metadata, {
            "distance_meters": 0, "accuracy_meters": 8.0,
            "recorded_at": reading["recorded_at"].isoformat(), "received_at": self.now.isoformat(),
        })


@override_settings(
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"], TRACKPULSE_LOCATION_HISTORY_SECONDS=0,
)
class RiderGPSInputTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="gps-service-rider", email="gps-service-rider@example.test",
            role=User.Role.RIDER, password=PASSWORD,
        )
        cls.rider = RiderProfile.objects.create(user=cls.user)

    def test_same_server_receipt_and_accuracy_arrive_in_both_records(self):
        observed_at = timezone.now()
        captured_at = observed_at + timedelta(seconds=2)
        with patch("django.utils.timezone.now", return_value=captured_at):
            report_rider_location(
                self.user, latitude=32.191, longitude=74.198, recorded_at=observed_at, accuracy_meters=12.5,
            )

        history = RiderLocation.objects.get(rider=self.rider)
        latest = LatestRiderLocation.objects.get(rider=self.rider)
        for reading in (history, latest):
            with self.subTest(model=type(reading).__name__):
                self.assertEqual(reading.recorded_at, observed_at)
                self.assertEqual(reading.received_at, captured_at)
                self.assertEqual(reading.accuracy_meters, 12.5)

    def test_http_accepts_legacy_location_and_numeric_accuracy_but_rejects_inferred_fields(self):
        client = new_client()
        login = post_json(client, "/api/auth/login/", {"email": self.user.email, "password": PASSWORD})
        self.assertEqual(login.status_code, 200)
        token = login.json()["access_token"]
        url = "/api/riders/me/location/"
        now = timezone.now()
        payload = {"latitude": 32.191, "longitude": 74.198, "recorded_at": (now - timedelta(seconds=2)).isoformat()}

        legacy = post_json(client, url, payload, token)
        self.assertEqual(legacy.status_code, 202)
        self.assertIsNone(legacy.json()["location"]["accuracy_meters"])
        self.assertIsNotNone(legacy.json()["location"]["received_at"])

        payload["recorded_at"] = (now - timedelta(seconds=1)).isoformat()
        for extra in (
            {"received_at": now.isoformat()}, {"accuracy_meters": True},
            {"accuracy_meters": -1}, {"accuracy_meters": 0}, {"accuracy_meters": "NaN"}, {"accuracy_meters": "Infinity"},
        ):
            with self.subTest(field=tuple(extra)):
                invalid = post_json(client, url, payload | extra, token)
                self.assertEqual(invalid.status_code, 400)
        valid = post_json(client, url, payload | {"accuracy_meters": 19.5}, token)
        self.assertEqual(valid.status_code, 202)
        self.assertEqual(valid.json()["location"]["accuracy_meters"], 19.5)
        self.assertEqual(RiderLocation.objects.filter(rider=self.rider).count(), 2)

    def test_database_accuracy_checks_allow_legacy_null_and_reject_nonfinite_or_negative(self):
        now = timezone.now()
        for model in (RiderLocation, LatestRiderLocation):
            for invalid in (-0.1, float("inf"), float("nan")):
                with self.subTest(model=model.__name__, invalid=invalid):
                    with self.assertRaises(IntegrityError), transaction.atomic():
                        model.objects.create(
                            rider=self.rider, latitude=0, longitude=0, recorded_at=now, accuracy_meters=invalid,
                        )

            legacy = model.objects.create(rider=self.rider, latitude=0, longitude=0, recorded_at=now)
            self.assertIsNone(legacy.accuracy_meters)
            self.assertIsNone(legacy.received_at)
