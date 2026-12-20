from io import StringIO
from unittest.mock import Mock, patch
from urllib.error import URLError

from django.core.management import CommandError, call_command
from django.test import LiveServerTestCase, SimpleTestCase, override_settings

from accounts.models import RiderProfile, User
from tracking.geo_distance import GeoDistanceService
from tracking.location_store import latest_positions
from tracking.management.commands import simulate_rider
from tracking.management.commands.simulate_rider import ROUTES, RiderApp, Route

PASSWORD = "Quiet-comet-782!development"


def metres(a, b):
    return GeoDistanceService.distance_km(a, b) * 1000


class FakeStop:
    """Lets the command wait a number of times without really waiting, then asks it to stop."""

    def __init__(self, waits):
        self.requested = False
        self.waited = []
        self._waits = waits

    def __call__(self, stdout):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def wait(self, seconds):
        self.waited.append(seconds)
        self.requested = len(self.waited) >= self._waits


class RouteTests(SimpleTestCase):
    def test_rider_moves_at_constant_speed_and_turns_around_at_the_end(self):
        for name, points in ROUTES.items():
            with self.subTest(route=name):
                route = Route(points)
                self.assertEqual(route.position(0), points[0])
                steps = [route.position(distance) for distance in range(0, 5000, 25)]
                self.assertTrue(all(metres(a, b) <= 25.1 for a, b in zip(steps, steps[1:])))
                length = sum(metres(a, b) for a, b in zip(points, points[1:]))
                self.assertLess(metres(route.position(length), points[-1]), 0.01)
                self.assertLess(metres(route.position(2 * length), points[0]), 0.01)

    def test_routes_are_independent(self):
        self.assertGreater(metres(ROUTES["a"][0], ROUTES["b"][0]), 500)


class ReportingTests(SimpleTestCase):
    def run_with(self, answers, waits):
        app = Mock(**{
            "sign_in.return_value": {"role": "RIDER"},
            "post.side_effect": [(200, {"rider": {"id": 7}}), *answers],
        })
        self.stop, output = FakeStop(waits), StringIO()
        with (
            patch.object(simulate_rider, "RiderApp", return_value=app),
            patch.object(simulate_rider, "GracefulStop", self.stop),
            patch.dict("os.environ", {"TRACKPULSE_SIMULATOR_PASSWORD": "secret"}),
        ):
            call_command("simulate_rider", "rider@example.test", stdout=output)
        readings = [call.args[1] for call in app.post.call_args_list[1:]]
        return readings, output.getvalue()

    def test_reading_that_was_not_accepted_is_sent_again_unchanged(self):
        unavailable = (503, {"error": {"code": "location_not_accepted"}})
        readings, output = self.run_with([unavailable, (None, {}), (202, {}), (202, {})], waits=4)
        self.assertEqual(readings[0], readings[1])
        self.assertEqual(readings[1], readings[2])
        self.assertGreater(readings[3]["recorded_at"], readings[2]["recorded_at"])
        self.assertEqual(self.stop.waited, [1, 1, 3, 3])
        self.assertIn("503 location_not_accepted", output)
        self.assertIn("no answer from the server", output)

    def test_next_reading_follows_after_three_failed_attempts(self):
        readings, output = self.run_with([(503, {})] * 3 + [(202, {})], waits=5)
        self.assertEqual(len({reading["recorded_at"] for reading in readings[:3]}), 1)
        self.assertNotEqual(readings[2]["recorded_at"], readings[3]["recorded_at"])
        self.assertIn("The next reading replaces this one.", output)

    def test_refusal_stops_the_simulation(self):
        with self.assertRaisesMessage(CommandError, "The reading was refused (401 authentication_required)."):
            self.run_with([(401, {"error": {"code": "authentication_required"}})], waits=5)


@override_settings(DEBUG=True, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False, TRACKPULSE_REFRESH_COOKIE_SECURE=False,
                   SECURE_SSL_REDIRECT=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class SimulatorAgainstTheServerTests(LiveServerTestCase):
    """Sends real HTTP requests, so sign-in, CSRF protection and token renewal are part of the test."""

    # "localhost" tries IPv6 first, which costs two seconds per request on Windows.
    host = "127.0.0.1"

    def setUp(self):
        self.user = User.objects.create_user(
            username="simulated", email="simulated@example.test", role=User.Role.RIDER, password=PASSWORD,
        )

    def simulate(self, waits):
        output = StringIO()
        with (
            patch.object(simulate_rider, "GracefulStop", FakeStop(waits)),
            patch.dict("os.environ", {"TRACKPULSE_SIMULATOR_PASSWORD": PASSWORD}),
        ):
            call_command("simulate_rider", self.user.email, "--server", self.live_server_url, stdout=output)
        return output.getvalue()

    def test_rider_goes_online_and_moves(self):
        output = self.simulate(waits=3)
        rider = RiderProfile.objects.get(user=self.user)
        self.assertTrue(rider.is_online)
        self.assertEqual(output.count("accepted"), 3)
        position = latest_positions([rider.pk])[rider.pk]
        self.assertAlmostEqual(metres(ROUTES["a"][0], position.point), 50, delta=6)

    def test_expired_access_token_is_renewed(self):
        app = RiderApp(self.live_server_url)
        app.sign_in(self.user.email, PASSWORD)
        app._access_token = expired = "expired"
        self.assertEqual(app.post("/api/riders/me/go-online/")[0], 200)
        self.assertNotEqual(app._access_token, expired)

    def test_wrong_password_and_wrong_role_are_explained(self):
        User.objects.filter(pk=self.user.pk).update(role=User.Role.CUSTOMER)
        with self.assertRaisesMessage(CommandError, "is not a rider account"):
            self.simulate(waits=1)
        self.user.set_password("Another-comet-782!development")
        self.user.save()
        with self.assertRaisesMessage(CommandError, "Sign-in failed (401"):
            self.simulate(waits=1)

    def test_unreachable_server_is_explained(self):
        with patch.object(RiderApp, "_open", side_effect=URLError("connection refused")):
            with self.assertRaisesMessage(CommandError, "Sign-in failed (no answer from the server)."):
                self.simulate(waits=1)
