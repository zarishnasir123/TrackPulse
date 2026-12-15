from datetime import timedelta
from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from accounts.models import RiderProfile, User
from accounts.services import start_session

from tracking.models import LatestRiderLocation, RiderLocation
from tracking.services import record_rider_location


PROFILE = "/api/riders/me/"
ONLINE = f"{PROFILE}go-online/"
OFFLINE = f"{PROFILE}go-offline/"
LOCATION = f"{PROFILE}location/"
PASSWORD = "Quiet-comet-782!development"


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class RiderAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="phase7_rider", email="rider@example.test", role=User.Role.RIDER,
            password=PASSWORD,
        )
        cls.other = User.objects.create_user(
            username="other_rider", email="other@example.test", role=User.Role.RIDER,
            password=PASSWORD,
        )
        cls.customer = User.objects.create_user(
            username="phase7_customer", email="customer@example.test", password=PASSWORD,
        )
        _, issued = start_session(cls.user.email, PASSWORD, "Rider API test")
        cls.rider_access = issued.access_token
        _, issued = start_session(cls.customer.email, PASSWORD, "Rider API test")
        cls.customer_access = issued.access_token

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)

    def request(self, method, url, *, payload=None, bearer=None):
        headers = {"HTTP_AUTHORIZATION": f"Bearer {bearer or self.rider_access}"}
        if method == "get":
            return self.client.get(url, **headers)
        masked = self.client.get("/api/auth/csrf/").json()["csrf_token"]
        headers["HTTP_X_CSRFTOKEN"] = masked
        return getattr(self.client, method)(
            url, data={} if payload is None else payload, content_type="application/json", **headers
        )

    def location(self, sample_time, **updates):
        payload = {
            "latitude": 31.5204,
            "longitude": "74.358700",
            "recorded_at": sample_time.isoformat(),
        }
        payload.update(updates)
        return self.request("post", LOCATION, payload=payload)

    def test_rider_profile_is_own_profile_and_lazily_provisioned(self):
        other_profile = RiderProfile.objects.create(
            user=self.other, vehicle_type=RiderProfile.VehicleType.CAR
        )

        response = self.request("get", PROFILE)

        self.assertEqual(response.status_code, 200)
        rider = response.json()["rider"]
        self.assertEqual(rider["user_id"], self.user.pk)
        self.assertNotEqual(rider["id"], other_profile.pk)
        self.assertEqual(rider["availability_status"], "AVAILABLE")
        self.assertFalse(rider["is_online"])
        self.assertIsNone(rider["latest_location"])
        self.assertIsNone(rider["last_seen_at"])
        self.assertEqual(RiderProfile.objects.filter(user=self.user).count(), 1)

    def test_rider_endpoints_require_jwt_and_rider_role(self):
        self.assertEqual(self.client.get(PROFILE).status_code, 401)
        for method, path in (
            ("get", PROFILE),
            ("patch", PROFILE),
            ("post", ONLINE),
            ("post", OFFLINE),
            ("post", LOCATION),
        ):
            with self.subTest(method=method, path=path):
                response = self.request(method, path, bearer=self.customer_access)
                self.assertEqual(response.status_code, 403)
        self.assertFalse(RiderProfile.objects.filter(user=self.customer).exists())

    def test_profile_patch_updates_vehicle_only_and_rejects_other_fields(self):
        response = self.request("patch", PROFILE, payload={"vehicle_type": "MOTORCYCLE"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["rider"]["vehicle_type"], "MOTORCYCLE")

        response = self.request(
            "patch",
            PROFILE,
            payload={
                "vehicle_type": "CAR",
                "availability_status": "AVAILABLE",
                "is_online": True,
                "user_id": self.other.pk,
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            set(response.json()["error"]["fields"]),
            {"availability_status", "is_online", "user_id"},
        )
        rider = RiderProfile.objects.get(user=self.user)
        self.assertEqual(rider.vehicle_type, RiderProfile.VehicleType.MOTORCYCLE)
        self.assertFalse(rider.is_online)

    def test_online_and_offline_preserve_backend_availability(self):
        profile = RiderProfile.objects.create(
            user=self.user, availability_status=RiderProfile.AvailabilityStatus.RESERVED
        )
        for path, is_online in ((ONLINE, True), (ONLINE, True), (OFFLINE, False)):
            with self.subTest(path=path):
                response = self.request("post", path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["rider"]["is_online"], is_online)
                self.assertEqual(response.json()["rider"]["availability_status"], "RESERVED")
        profile.refresh_from_db()
        self.assertFalse(profile.is_online)
        self.assertIsNotNone(profile.last_seen_at)

    def test_location_appends_history_and_replaces_latest_for_own_rider(self):
        first_time = timezone.now() - timedelta(seconds=10)
        second_time = first_time + timedelta(seconds=1)

        first = self.location(first_time)
        second = self.location(second_time, latitude="31.521234", longitude=74.359)
        profile_response = self.request("get", PROFILE)

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        latest = second.json()["location"]
        self.assertEqual(latest["latitude"], "31.521234")
        self.assertEqual(latest["longitude"], "74.359000")
        self.assertEqual(profile_response.json()["rider"]["latest_location"], latest)
        self.assertFalse(profile_response.json()["rider"]["is_online"])
        rider = RiderProfile.objects.get(user=self.user)
        self.assertEqual(RiderLocation.objects.filter(rider=rider).count(), 2)
        self.assertEqual(LatestRiderLocation.objects.get(rider=rider).recorded_at, second_time)
        self.assertFalse(RiderLocation.objects.filter(rider__user=self.other).exists())

    def test_older_equal_and_backdated_locations_are_rejected_without_writes(self):
        now = timezone.now()
        accepted_time = now - timedelta(seconds=10)
        self.assertEqual(self.location(accepted_time).status_code, 201)
        rider = RiderProfile.objects.get(user=self.user)
        last_seen_at = rider.last_seen_at

        for timestamp in (
            accepted_time,
            accepted_time - timedelta(seconds=1),
            now - timedelta(minutes=6),
        ):
            with self.subTest(timestamp=timestamp):
                response = self.location(timestamp, latitude="33.000000")
                self.assertEqual(response.status_code, 409)
                self.assertEqual(response.json()["error"]["code"], "stale_location")
        self.assertEqual(RiderLocation.objects.filter(rider=rider).count(), 1)
        self.assertEqual(LatestRiderLocation.objects.get(rider=rider).recorded_at, accepted_time)
        rider.refresh_from_db()
        self.assertEqual(rider.last_seen_at, last_seen_at)

    def test_rejects_a_backdated_first_location(self):
        response = self.location(timezone.now() - timedelta(minutes=6))

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "stale_location")
        self.assertFalse(RiderLocation.objects.exists())
        self.assertFalse(LatestRiderLocation.objects.exists())

    def test_gps_rejects_invalid_coordinates_timestamps_and_client_rider_identity(self):
        now = timezone.now()
        for field, value in (
            ("latitude", 91),
            ("longitude", "-180.000001"),
            ("latitude", "31.1234567"),
            ("latitude", "NaN"),
            ("recorded_at", "2026-12-15T10:00:00"),
            ("recorded_at", (now + timedelta(minutes=1)).isoformat()),
            ("rider_id", self.other.pk),
        ):
            with self.subTest(field=field, value=value):
                response = self.location(now, **{field: value})
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json()["error"]["fields"])
        self.assertFalse(RiderLocation.objects.exists())
        self.assertFalse(LatestRiderLocation.objects.exists())

    def test_unsafe_rider_request_requires_csrf(self):
        response = self.client.post(ONLINE, HTTP_AUTHORIZATION=f"Bearer {self.rider_access}")

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "csrf_failed")
        self.assertFalse(RiderProfile.objects.filter(user=self.user).exists())

    def test_location_history_is_rolled_back_when_latest_write_fails(self):
        rider = RiderProfile.objects.create(user=self.user)
        with patch("tracking.services.LatestRiderLocation.objects.update_or_create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                record_rider_location(
                    self.user, latitude=31, longitude=74, recorded_at=timezone.now()
                )

        self.assertFalse(RiderLocation.objects.filter(rider=rider).exists())
        self.assertFalse(LatestRiderLocation.objects.filter(rider=rider).exists())
        rider.refresh_from_db()
        self.assertIsNone(rider.last_seen_at)

    def test_database_enforces_history_uniqueness_and_coordinate_bounds(self):
        rider = RiderProfile.objects.create(user=self.user)
        timestamp = timezone.now()
        RiderLocation.objects.create(rider=rider, latitude=31, longitude=74, recorded_at=timestamp)

        with self.assertRaises(IntegrityError), transaction.atomic():
            RiderLocation.objects.create(rider=rider, latitude=32, longitude=75, recorded_at=timestamp)
        with self.assertRaises(IntegrityError), transaction.atomic():
            LatestRiderLocation.objects.create(rider=rider, latitude=91, longitude=75, recorded_at=timestamp)
