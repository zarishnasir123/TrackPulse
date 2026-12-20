"""Opens real WebSocket connections against the ASGI application and follows deliveries through them."""
from contextlib import asynccontextmanager
from datetime import timedelta
from unittest.mock import patch

from asgiref.sync import sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.db import OperationalError
from django.test import TestCase, override_settings
from django.utils import timezone
from redis import RedisError

from accounts.models import RiderProfile, User
from config.asgi import application
from core import redis_client
from events.models import OutboxEvent
from events.tests.test_business_events import consume
from live.snapshots import fleet_snapshot
from orders.models import Delivery
from orders.tests.test_delivery_integration import DROPOFF, LIFECYCLE_SETTINGS, PICKUP, DeliveryScenario
from tracking.location_store import save_if_newer
from tracking.models import LatestRiderLocation
from tracking.positions import RiderPosition

FLEET_TICKET = "/api/live/fleet/ticket/"


def ticket_url(delivery):
    return f"/api/live/deliveries/{delivery.pk}/ticket/"


def point(message):
    return f"{message['latitude']:.6f}", f"{message['longitude']:.6f}"


@override_settings(**LIFECYCLE_SETTINGS, TRACKPULSE_LIVE_REFRESH_SECONDS=60, TRACKPULSE_LOCATION_CACHE_SECONDS=60)
class LiveTrackingTests(DeliveryScenario, TestCase):
    def setUp(self):
        super().setUp()
        # Channels refreshes its database connections, but here it would close the test's transaction.
        patcher = patch("channels.db.close_old_connections")
        patcher.start()
        self.addCleanup(patcher.stop)

    async def ticket(self, role, url):
        response = await sync_to_async(self.post)(role, url)
        self.assertEqual(response.status_code, 201)
        return response.json()

    @asynccontextmanager
    async def connection(self, path, ticket="", origin=b"http://127.0.0.1:8000"):
        """Open a WebSocket and give it to the test, or None if the server refused it."""
        socket = WebsocketCommunicator(application, f"{path}?ticket={ticket}", headers=[(b"origin", origin)])
        connected, _ = await socket.connect()
        try:
            yield socket if connected else None
        finally:
            await socket.disconnect()

    @asynccontextmanager
    async def live(self, role, url):
        """Get a ticket over HTTP and open the WebSocket with it, as a browser does."""
        ticket = await self.ticket(role, url)
        async with self.connection(ticket["websocket_path"], ticket["ticket"]) as socket:
            self.assertIsNotNone(socket)
            yield socket

    async def closing_code(self, socket):
        """Read on until the server closes the connection."""
        for _ in range(50):
            message = await socket.receive_output(timeout=3)
            if message["type"] == "websocket.close":
                return message.get("code", 1000)
        self.fail("The server keeps the connection open.")

    async def next_message(self, socket, kind):
        """Skip the regular snapshots until a message of this kind arrives."""
        for _ in range(50):
            message = await socket.receive_json_from(timeout=3)
            if message["type"] == kind:
                return message
        self.fail(f"No {kind} arrived.")

    async def move(self, rider="rider", position=PICKUP):
        response = await sync_to_async(self.gps)(rider, position)
        return response.json()["location"]["recorded_at"]

    def deliver_events(self):
        """Let the Kafka consumers handle everything that is waiting in the outbox."""
        with self.captureOnCommitCallbacks(execute=True):
            consume(OutboxEvent.objects.all())

    async def test_customer_gets_a_snapshot_and_then_every_new_position(self):
        delivery, _ = await sync_to_async(self.assigned_delivery)()
        first = await self.move()
        async with self.live("customer", ticket_url(delivery)) as socket:
            snapshot = await socket.receive_json_from()
            location = snapshot.pop("location")
            self.assertEqual(snapshot, {
                "type": "tracking.snapshot", "delivery_id": delivery.pk, "status": "ASSIGNED", "rider_id": self.rider.pk,
            })
            self.assertEqual((point(location), location["recorded_at"], location["is_stale"]), (PICKUP, first, False))

            second = await self.move(position=DROPOFF)
            update = await socket.receive_json_from()
            self.assertGreater(update.pop("sequence"), location["sequence"])
            self.assertEqual(update, {
                "type": "location.update", "delivery_id": delivery.pk, "rider_id": self.rider.pk, "status": "ASSIGNED",
                "latitude": float(DROPOFF[0]), "longitude": float(DROPOFF[1]), "recorded_at": second,
            })

    async def test_position_reaches_its_customer_and_the_dispatchers_but_nobody_else(self):
        first, _ = await sync_to_async(self.assigned_delivery)()
        second = await sync_to_async(self.place_delivery)("other_customer")
        offer = await sync_to_async(self.offer_next)(second, "other_rider")
        self.assertEqual((await sync_to_async(self.post)("other_rider", self.offer_url(offer))).status_code, 200)

        async with (
            self.live("customer", ticket_url(first)) as customer,
            self.live("customer", ticket_url(first)) as second_tab,
            self.live("other_customer", ticket_url(second)) as other_customer,
            self.live("dispatcher", FLEET_TICKET) as dispatcher,
        ):
            for socket in (customer, second_tab, other_customer, dispatcher):
                await socket.receive_json_from()
            await self.move("rider", DROPOFF)
            for socket in (customer, second_tab, dispatcher):
                update = await socket.receive_json_from()
                self.assertEqual((update["rider_id"], update["delivery_id"]), (self.rider.pk, first.pk))
            self.assertTrue(await other_customer.receive_nothing())

            await self.move("other_rider", DROPOFF)
            self.assertEqual((await other_customer.receive_json_from())["rider_id"], self.other_rider.pk)
            self.assertEqual((await dispatcher.receive_json_from())["delivery_id"], second.pk)
            self.assertTrue(await customer.receive_nothing())

    async def test_customer_stops_seeing_the_rider_at_once_when_the_delivery_is_completed(self):
        delivery, _ = await sync_to_async(self.assigned_delivery)()
        await sync_to_async(self.at_dropoff)(delivery)
        async with self.live("customer", ticket_url(delivery)) as customer, self.live("dispatcher", FLEET_TICKET) as fleet:
            self.assertEqual((await customer.receive_json_from())["status"], "ARRIVED_AT_DROPOFF")
            await fleet.receive_json_from()
            otp = (await sync_to_async(self.generate_code)(delivery))["otp"]
            await sync_to_async(self.action)(delivery, "complete", Delivery.Status.DELIVERED, data={"otp": otp})

            # The event is still in the outbox, so Kafka knows nothing yet. PostgreSQL already decides.
            await self.move()
            self.assertIsNone((await fleet.receive_json_from())["delivery_id"])
            self.assertTrue(await customer.receive_nothing())

            await sync_to_async(self.deliver_events)()
            self.assertEqual(await customer.receive_json_from(), {
                "type": "tracking.ended", "delivery_id": delivery.pk, "status": "DELIVERED",
            })
            self.assertEqual(await self.closing_code(customer), 1000)
        response = await sync_to_async(self.post)("customer", ticket_url(delivery))
        self.assertEqual((response.status_code, response.json()["error"]["code"]), (409, "tracking_ended"))

    async def test_open_page_follows_the_order_from_before_the_assignment(self):
        delivery = await sync_to_async(self.place_delivery)()
        async with self.live("customer", ticket_url(delivery)) as socket:
            snapshot = await socket.receive_json_from()
            self.assertEqual((snapshot["status"], snapshot["rider_id"], snapshot["location"]), ("PLACED", None, None))

            offer = await sync_to_async(self.offer_next)(delivery)
            await sync_to_async(self.post)("rider", self.offer_url(offer))
            await sync_to_async(self.deliver_events)()
            snapshot = await socket.receive_json_from()
            self.assertEqual((snapshot["status"], snapshot["rider_id"]), ("ASSIGNED", self.rider.pk))
            # The position that won the rider this delivery is from before the assignment.
            self.assertIsNone(snapshot["location"])

    async def test_reconnecting_shows_the_newest_position(self):
        delivery, _ = await sync_to_async(self.assigned_delivery)()
        async with self.live("customer", ticket_url(delivery)) as socket:
            await socket.receive_json_from()
        for position in (PICKUP, DROPOFF):
            newest = await self.move(position=position)
        async with self.live("customer", ticket_url(delivery)) as socket:
            location = (await socket.receive_json_from())["location"]
            self.assertEqual((point(location), location["recorded_at"]), (DROPOFF, newest))

    async def test_lost_signal_is_marked(self):
        delivery, _ = await sync_to_async(self.assigned_delivery)()
        now = timezone.now()
        await sync_to_async(Delivery.objects.filter(pk=delivery.pk).update)(assigned_at=now - timedelta(minutes=5))
        await sync_to_async(LatestRiderLocation.objects.filter(rider=self.rider).update)(
            recorded_at=now - timedelta(seconds=61),
        )
        # By then the key in Redis has expired, so the last sample has to answer.
        redis_client.get_redis().flushall()
        async with self.live("customer", ticket_url(delivery)) as socket:
            self.assertTrue((await socket.receive_json_from())["location"]["is_stale"])

    async def test_repeated_and_late_readings_are_not_sent_on(self):
        async with self.live("dispatcher", FLEET_TICKET) as socket:
            await socket.receive_json_from()
            now = timezone.now()
            for seconds in (0, 0, -3):
                reading = self.reading(timestamp=now + timedelta(seconds=seconds))
                response = await sync_to_async(self.post)("rider", "/api/riders/me/location/", reading)
                self.assertEqual(response.status_code, 202)
            self.assertEqual((await socket.receive_json_from())["recorded_at"], now.isoformat())
            self.assertTrue(await socket.receive_nothing())

    @override_settings(TRACKPULSE_LIVE_REFRESH_SECONDS=0.05)
    async def test_connection_joins_its_group_again_when_redis_has_forgotten_it(self):
        async with self.live("dispatcher", FLEET_TICKET) as socket:
            await socket.receive_json_from()
            get_channel_layer().groups.clear()
            await self.next_message(socket, "fleet.snapshot")
            recorded_at = await self.move()
            self.assertEqual((await self.next_message(socket, "location.update"))["recorded_at"], recorded_at)

    async def test_reading_from_a_backlog_is_not_shown_as_live(self):
        async with self.live("dispatcher", FLEET_TICKET) as socket:
            await socket.receive_json_from()
            old = self.reading(timestamp=timezone.now() - timedelta(seconds=61))
            self.assertEqual((await sync_to_async(self.post)("rider", "/api/riders/me/location/", old)).status_code, 202)
            self.assertTrue(await socket.receive_nothing())
            await self.move()
            self.assertEqual((await socket.receive_json_from())["rider_id"], self.rider.pk)

    async def test_connection_is_refused_without_a_valid_ticket(self):
        delivery, _ = await sync_to_async(self.assigned_delivery)()
        path = f"/ws/tracking/{delivery.pk}/"
        mine = (await self.ticket("customer", ticket_url(delivery)))["ticket"]
        async with self.connection(path, mine) as socket:
            self.assertIsNotNone(socket)
        for name, kwargs in {
            "no ticket": {"path": path},
            "unknown ticket": {"path": path, "ticket": "guess"},
            "used ticket": {"path": path, "ticket": mine},
            "ticket for a delivery used for the fleet": {
                "path": "/ws/fleet/", "ticket": (await self.ticket("customer", ticket_url(delivery)))["ticket"],
            },
            "page of another site": {
                "path": path, "ticket": (await self.ticket("customer", ticket_url(delivery)))["ticket"],
                "origin": b"https://evil.example",
            },
        }.items():
            with self.subTest(name):
                async with self.connection(**kwargs) as socket:
                    self.assertIsNone(socket)

    async def test_ticket_of_an_ended_session_or_a_changed_role_opens_nothing(self):
        delivery, _ = await sync_to_async(self.assigned_delivery)()
        path = f"/ws/tracking/{delivery.pk}/"
        for name, change in {
            "role": lambda: User.objects.filter(pk=self.customer.pk).update(role=User.Role.RIDER),
            "session": lambda: self.customer.auth_sessions.update(revoked_at=timezone.now()),
        }.items():
            ticket = (await self.ticket("customer", ticket_url(delivery)))["ticket"]
            await sync_to_async(change)()
            with self.subTest(name):
                async with self.connection(path, ticket) as socket:
                    self.assertIsNone(socket)
            await sync_to_async(User.objects.filter(pk=self.customer.pk).update)(role=User.Role.CUSTOMER)

    @override_settings(TRACKPULSE_LIVE_REFRESH_SECONDS=0.05)
    async def test_open_connection_ends_with_its_session(self):
        delivery, _ = await sync_to_async(self.assigned_delivery)()
        async with self.live("customer", ticket_url(delivery)) as socket:
            self.assertEqual((await socket.receive_json_from())["type"], "tracking.snapshot")
            await sync_to_async(self.post)("customer", "/api/auth/logout/")
            self.assertEqual(await self.closing_code(socket), 4401)

    @override_settings(TRACKPULSE_LIVE_REFRESH_SECONDS=0.05)
    async def test_regular_snapshot_repairs_a_lost_message(self):
        delivery, _ = await sync_to_async(self.assigned_delivery)()
        async with self.live("customer", ticket_url(delivery)) as socket:
            await socket.receive_json_from()
            with patch("live.broadcast.get_channel_layer", side_effect=RedisError), self.assertLogs("live", "WARNING"):
                recorded_at = await self.move()
            for _ in range(20):
                location = (await socket.receive_json_from())["location"]
                if location is not None:
                    break
            self.assertEqual(location["recorded_at"], recorded_at)

    @override_settings(TRACKPULSE_LIVE_REFRESH_SECONDS=0.05)
    async def test_connection_whose_permission_cannot_be_checked_is_closed(self):
        delivery, _ = await sync_to_async(self.assigned_delivery)()
        async with self.live("customer", ticket_url(delivery)) as socket:
            await socket.receive_json_from()
            with patch("live.consumers.find_active_session", side_effect=OperationalError), self.assertLogs("live", "WARNING"):
                self.assertEqual(await self.closing_code(socket), 1011)

    def test_dashboards_know_where_to_get_a_ticket(self):
        for page, ticket in (("customer", "/api/live/deliveries/0/ticket/"), ("dispatcher", FLEET_TICKET)):
            with self.subTest(page=page):
                response = self.client.get(f"/{page}/dashboard/")
                self.assertContains(response, ticket)
                self.assertContains(response, "tracking/live_connection.js")

    def test_fleet_snapshot_shows_riders_who_are_online_or_carry_a_delivery(self):
        delivery, _ = self.assigned_delivery()
        self.post("rider", "/api/riders/me/go-offline/")
        offline = RiderProfile.objects.create(
            user=User.objects.create_user(username="resting", email="resting@example.test", role=User.Role.RIDER),
        )
        now = timezone.now()
        save_if_newer(RiderPosition(offline.pk, 32.0, 74.0, recorded_at=now, received_at=now))

        riders = {rider["rider_id"]: rider for rider in fleet_snapshot()["riders"]}
        self.assertEqual(set(riders), {self.rider.pk, self.other_rider.pk})
        busy, waiting = riders[self.rider.pk], riders[self.other_rider.pk]
        self.assertEqual((busy["is_online"], busy["availability_status"], busy["delivery_id"]), (False, "BUSY", delivery.pk))
        self.assertEqual(point(busy["location"]), PICKUP)
        self.assertEqual((waiting["username"], waiting["delivery_id"], waiting["location"]), ("lifecycle-other_rider", None, None))
