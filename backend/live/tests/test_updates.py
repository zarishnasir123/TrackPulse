"""The connection that every signed-in page keeps open."""
from unittest.mock import patch

from asgiref.sync import sync_to_async
from django.test import TestCase, override_settings

from accounts.models import User
from events.models import OutboxEvent
from events.tests.test_business_events import consume
from live.tests.scenario import LiveScenario
from notifications.models import Notification
from orders.tests.test_delivery_integration import LIFECYCLE_SETTINGS

UPDATES_TICKET = "/api/live/updates/ticket/"


@override_settings(**LIFECYCLE_SETTINGS, TRACKPULSE_LIVE_REFRESH_SECONDS=60)
class UpdatesTests(LiveScenario, TestCase):
    def deliver_events(self):
        with self.captureOnCommitCallbacks(execute=True):
            consume(OutboxEvent.objects.all())

    async def read(self, socket):
        """Read everything that has arrived, by type."""
        messages = {}
        while not await socket.receive_nothing():
            message = await socket.receive_json_from()
            messages.setdefault(message["type"], []).append(message)
        return messages

    async def test_notification_appears_once_on_the_recipients_open_pages_only(self):
        await sync_to_async(self.place_delivery)()
        async with (
            self.live("customer", UPDATES_TICKET) as customer, self.live("customer", UPDATES_TICKET) as second_tab,
            self.live("other_customer", UPDATES_TICKET) as other,
        ):
            for socket in (customer, second_tab, other):
                self.assertEqual(await socket.receive_json_from(), {"type": "updates.snapshot", "unread_count": 0})
            # Kafka delivers the event twice.
            await sync_to_async(self.deliver_events)()
            await sync_to_async(self.deliver_events)()
            saved = await sync_to_async(Notification.objects.get)()
            for socket in (customer, second_tab):
                messages = await self.read(socket)
                self.assertEqual(list(messages), ["notification.created"])
                self.assertEqual([m["notification"]["id"] for m in messages["notification.created"]], [saved.pk])
            self.assertEqual(await self.read(other), {})

            await sync_to_async(self.post)("customer", f"/api/notifications/{saved.pk}/read/")
            self.assertEqual(await second_tab.receive_json_from(), {"type": "updates.snapshot", "unread_count": 0})

    async def test_only_dispatchers_learn_that_numbers_have_changed(self):
        async with self.live("dispatcher", UPDATES_TICKET) as dispatcher, self.live("rider", UPDATES_TICKET) as rider:
            for socket in (dispatcher, rider):
                await socket.receive_json_from()
            delivery = await sync_to_async(self.place_delivery)()
            await sync_to_async(self.deliver_events)()
            changes = (await self.read(dispatcher))["operations.changed"]
            self.assertEqual({(c["topic"], c["order_id"]) for c in changes}, {
                ("analytics", delivery.order_id), ("delivery", delivery.order_id),
            })
            self.assertEqual(await self.read(rider), {})

    async def test_fleet_map_shows_at_once_that_a_rider_got_a_delivery(self):
        # The regular snapshot would come after a minute in this test.
        async with self.live("dispatcher", "/api/live/fleet/ticket/") as fleet:
            await fleet.receive_json_from()
            delivery, _ = await sync_to_async(self.assigned_delivery)()
            await sync_to_async(self.deliver_events)()
            snapshots = (await self.read(fleet))["fleet.snapshot"]
        rider = next(rider for rider in snapshots[-1]["riders"] if rider["rider_id"] == self.rider.pk)
        self.assertEqual((rider["order_id"], rider["delivery_status"]), (delivery.order_id, "ASSIGNED"))

    @override_settings(TRACKPULSE_LIVE_REFRESH_SECONDS=0.05)
    async def test_changed_role_ends_the_connection(self):
        async with self.live("dispatcher", UPDATES_TICKET) as socket:
            await socket.receive_json_from()
            await sync_to_async(User.objects.filter(pk=self.dispatcher.pk).update)(role=User.Role.CUSTOMER)
            self.assertEqual(await self.closing_code(socket), 4401)

    def test_lost_broadcast_does_not_lose_the_notification(self):
        self.place_delivery()
        with patch("live.broadcast.get_channel_layer", side_effect=OSError), self.assertLogs("live", "WARNING"):
            self.deliver_events()
        self.assertEqual(self.get("customer", "/api/notifications/").json()["count"], 1)

    def test_everybody_signed_in_gets_a_ticket(self):
        for role in ("customer", "rider", "dispatcher"):
            self.assertEqual(self.post(role, UPDATES_TICKET).json()["websocket_path"], "/ws/updates/")
        self.assert_error(self.client.post(UPDATES_TICKET), 401)
