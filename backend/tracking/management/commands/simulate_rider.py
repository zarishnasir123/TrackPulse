import json
import os
from getpass import getpass
from http.cookiejar import CookieJar
from itertools import pairwise
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from events.worker import GracefulStop
from tracking.geo_distance import GeoDistanceService

# Points along streets in Gujranwala. Road data: © OpenStreetMap contributors.
ROUTES = {
    # From the drop-off of the demo order in Swagger to its pickup.
    "a": (
        (32.187700, 74.194500), (32.187906, 74.194735), (32.189520, 74.194739), (32.189520, 74.195279),
        (32.189521, 74.195944), (32.190059, 74.195928), (32.190065, 74.196692), (32.191162, 74.196692),
        (32.191155, 74.197398), (32.191148, 74.198118), (32.191000, 74.198000),
    ),
    # Another part of the city, about two kilometres away.
    "b": (
        (32.180477, 74.184945), (32.180378, 74.184015), (32.179690, 74.184007), (32.179597, 74.183512),
        (32.178478, 74.183851), (32.176454, 74.184434), (32.175486, 74.184733), (32.173732, 74.185276),
        (32.172435, 74.185664),
    ),
}
ATTEMPTS_PER_READING = 3
RETRY_SECONDS = 1


class Route:
    """A path that the rider follows to its end and back again, over and over."""

    def __init__(self, points):
        self._sections = [
            (start, end, GeoDistanceService.distance_km(start, end) * 1000) for start, end in pairwise(points)
        ]
        self._length = sum(length for _, _, length in self._sections)

    def position(self, travelled):
        """Return the point that is this many metres away from the start."""
        remaining = travelled % (2 * self._length)
        if remaining > self._length:
            remaining = 2 * self._length - remaining
        for start, end, length in self._sections:
            if remaining <= length:
                return tuple(a + (b - a) * remaining / length for a, b in zip(start, end))
            remaining -= length
        return self._sections[-1][1]


class RiderApp:
    """Talks to the public API only, exactly like the app on a rider's phone."""

    def __init__(self, server):
        self._server = server.rstrip("/")
        self._opener = build_opener(HTTPCookieProcessor(CookieJar()))
        self._csrf_token = None
        self._access_token = None

    def sign_in(self, email, password):
        status, data = self._request("/api/auth/login/", {"email": email, "password": password})
        if status != 200:
            raise CommandError(f"Sign-in failed ({_reason(status, data)}).")
        self._access_token = data["access_token"]
        # Signing in also changes the CSRF token.
        self._csrf_token = None
        return data["user"]

    def post(self, path, body=None):
        status, data = self._request(path, body)
        if status == 401:
            # The access token lives for 15 minutes. The refresh cookie gets a new one.
            renewed, tokens = self._request("/api/auth/refresh/")
            if renewed == 200:
                self._access_token = tokens["access_token"]
                status, data = self._request(path, body)
        return status, data

    def _request(self, path, body=None):
        """Return the status and the answer. The status is None if the server could not be reached."""
        try:
            if self._csrf_token is None:
                self._csrf_token = self._open(Request(f"{self._server}/api/auth/csrf/"))[1]["csrf_token"]
            headers = {"Content-Type": "application/json", "X-CSRFToken": self._csrf_token}
            if self._access_token:
                headers["Authorization"] = f"Bearer {self._access_token}"
            return self._open(Request(self._server + path, json.dumps(body or {}).encode(), headers, method="POST"))
        except OSError:
            return None, {}

    def _open(self, request):
        try:
            with self._opener.open(request, timeout=10) as response:
                return response.status, json.load(response)
        except HTTPError as error:
            # An error status still has a JSON answer, except if it comes from the server itself.
            try:
                return error.code, json.load(error)
            except ValueError:
                return error.code, {}


class Command(BaseCommand):
    help = "Play a rider's phone: sign in, go online and report a GPS position every few seconds until Ctrl+C."

    def add_arguments(self, parser):
        parser.add_argument("email", help="Login email of a rider account. The password is asked for.")
        parser.add_argument("--route", choices=sorted(ROUTES), default="a", help="Where the rider drives (default: a).")
        parser.add_argument("--interval", type=float, default=3, help="Seconds between two readings (default: 3).")
        parser.add_argument("--speed", type=float, default=30, help="Speed in km/h (default: 30).")
        parser.add_argument("--server", default="http://127.0.0.1:8000", help="Address of the TrackPulse server.")

    def handle(self, *args, email, route, interval, speed, server, **options):
        if interval <= 0 or speed < 0:
            raise CommandError("The interval must be positive and the speed must not be negative.")
        # The variable is for scripts. A password on the command line would stay in the shell's history.
        password = os.environ.get("TRACKPULSE_SIMULATOR_PASSWORD") or getpass(f"Password for {email}: ")

        app = RiderApp(server)
        if app.sign_in(email, password)["role"] != "RIDER":
            raise CommandError(f"{email} is not a rider account.")
        status, data = app.post("/api/riders/me/go-online/")
        if status != 200:
            raise CommandError(f"Could not go online ({_reason(status, data)}).")

        self.stdout.write(f"Rider #{data['rider']['id']} is online and drives route {route}. Press Ctrl+C to stop.")
        path, travelled = Route(ROUTES[route]), 0
        with GracefulStop(self.stdout) as stop:
            while not stop.requested:
                self._report(app, path.position(travelled), stop)
                travelled += speed / 3.6 * interval
                stop.wait(interval)
        self.stdout.write("GPS stopped. The rider is still online, as after a lost signal.")

    def _report(self, app, point, stop):
        """Send one reading. If the server does not accept it, send the very same reading again."""
        now = timezone.now()
        reading = {
            "latitude": f"{point[0]:.6f}", "longitude": f"{point[1]:.6f}",
            "recorded_at": now.isoformat(), "accuracy_meters": 8,
        }
        line = f"{timezone.localtime(now):%H:%M:%S}  {reading['latitude']}, {reading['longitude']}"
        for _ in range(ATTEMPTS_PER_READING):
            status, data = app.post("/api/riders/me/location/", reading)
            if status == 202:
                self.stdout.write(f"{line}  accepted")
                return
            if status is not None and status < 500:
                raise CommandError(f"The reading was refused ({_reason(status, data)}).")
            self.stdout.write(f"{line}  not accepted ({_reason(status, data)})")
            stop.wait(RETRY_SECONDS)
            if stop.requested:
                return
        self.stdout.write("          The next reading replaces this one.")


def _reason(status, data):
    if status is None:
        return "no answer from the server"
    return f"{status} {data.get('error', {}).get('code', '')}".strip()
