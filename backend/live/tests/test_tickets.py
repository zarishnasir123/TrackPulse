from channels_redis.core import RedisChannelLayer
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from config.settings import base as project_settings
from core import redis_client
from core.test_runner import redis_down
from live.tickets import issue_ticket, redeem_ticket
from orders.models import Delivery
from orders.tests.test_delivery_integration import LIFECYCLE_SETTINGS, DeliveryScenario

FLEET_TICKET = "/api/live/fleet/ticket/"


class ChannelLayerSettingsTests(SimpleTestCase):
    def test_waiting_for_a_message_is_not_mistaken_for_a_broken_connection(self):
        """The tests use an in-memory layer, so only the settings can show this problem."""
        host, = project_settings.CHANNEL_LAYERS["default"]["CONFIG"]["hosts"]
        self.assertGreater(host["socket_timeout"], RedisChannelLayer.brpop_timeout)


@override_settings(**LIFECYCLE_SETTINGS, TRACKPULSE_LIVE_TICKET_SECONDS=30, TRACKPULSE_LIVE_REFRESH_SECONDS=15)
class TicketTests(DeliveryScenario, TestCase):
    def session(self):
        return self.customer.auth_sessions.get()

    def test_ticket_works_once(self):
        ticket = issue_ticket(self.session(), "/ws/tracking/501/")
        self.assertEqual(redeem_ticket(ticket, "/ws/tracking/501/"), self.session())
        self.assertIsNone(redeem_ticket(ticket, "/ws/tracking/501/"))

    def test_ticket_is_lost_when_it_is_tried_on_another_path(self):
        ticket = issue_ticket(self.session(), "/ws/tracking/501/")
        self.assertIsNone(redeem_ticket(ticket, "/ws/tracking/502/"))
        self.assertIsNone(redeem_ticket(ticket, "/ws/tracking/501/"))

    def test_ticket_expires_and_is_stored_as_a_hash_only(self):
        ticket = issue_ticket(self.session(), "/ws/tracking/501/")
        redis = redis_client.get_redis()
        key, = redis.keys("live:ticket:*")
        self.assertEqual(redis.ttl(key), 30)
        self.assertNotIn(ticket, key + redis.get(key))

    def test_ticket_ends_with_its_session(self):
        ticket = issue_ticket(self.session(), "/ws/tracking/501/")
        self.customer.auth_sessions.update(revoked_at=timezone.now())
        self.assertIsNone(redeem_ticket(ticket, "/ws/tracking/501/"))

    def test_customer_gets_a_ticket_for_an_own_open_delivery_only(self):
        delivery = self.place_delivery()
        url = f"/api/live/deliveries/{delivery.pk}/ticket/"
        response = self.post("customer", url)
        self.assertEqual(response.status_code, 201)
        self.assertIn("no-store", response.headers["Cache-Control"])
        data = response.json()
        self.assertGreater(len(data.pop("ticket")), 40)
        self.assertEqual(data, {"websocket_path": f"/ws/tracking/{delivery.pk}/", "expires_in": 30, "refresh_seconds": 15})

        self.assert_error(self.client.post(url), 401)
        self.assert_error(self.post("other_customer", url), 404)
        self.assert_error(self.post("customer", "/api/live/deliveries/999999/ticket/"), 404)
        self.assert_error(self.post("rider", url), 403)
        self.assert_error(self.post("customer", url, {"rider_id": 1}), 400)
        self.assertEqual(self.cancel(delivery).status_code, 200)
        self.assert_error(self.post("customer", url), 409, "tracking_ended")

    def test_fleet_ticket_is_for_dispatchers(self):
        response = self.post("dispatcher", FLEET_TICKET)
        self.assertEqual((response.status_code, response.json()["websocket_path"]), (201, "/ws/fleet/"))
        for role in ("customer", "rider"):
            self.assert_error(self.post(role, FLEET_TICKET), 403)

    def test_redis_outage_is_reported(self):
        delivery = self.place_delivery()
        with redis_down():
            response = self.post("customer", f"/api/live/deliveries/{delivery.pk}/ticket/")
        self.assert_error(response, 503, "live_tracking_unavailable")
        self.assertEqual(Delivery.objects.get().status, "PLACED")
