import asyncio
import logging
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.conf import settings

from accounts.authentication import find_active_session
from accounts.models import User
from core.redis_client import RedisUnavailable

from .broadcast import FLEET_GROUP, delivery_group
from .snapshots import delivery_snapshot, fleet_snapshot
from .tickets import redeem_ticket

logger = logging.getLogger(__name__)

# Close codes from 4000 on are free for applications. The browser then has to ask for a new ticket.
ACCESS_ENDED = 4401
SERVER_ERROR = 1011


class LiveConsumer(AsyncJsonWebsocketConsumer):
    """One open browser connection. It passes on what arrives in its group.

    Not to be confused with the Kafka consumers in the events app: those read topics in a worker,
    this one lives in the web server for as long as the page is open.
    """

    roles = ()
    group = None
    session = None
    refreshing = None

    def snapshot(self, user):
        """Return the current state for this user, or None if they may not see it."""
        raise NotImplementedError

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            # Also runs when Redis fails, in which case disconnect() is never called.
            if self.refreshing is not None:
                self.refreshing.cancel()

    async def connect(self):
        if not await database_sync_to_async(self._admit)():
            # Closing before accept() refuses the handshake, so the browser never gets any data.
            await self.close()
            return
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()
        # The snapshot is read after joining the group, so an update in between cannot get lost.
        if await self._refresh():
            self.refreshing = asyncio.create_task(self._refresh_regularly())

    async def disconnect(self, code):
        await self.channel_layer.group_discard(self.group, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None):
        """Ignore whatever the browser sends. Everything it may ask for has an HTTP API."""

    async def location_update(self, message):
        await self.send_json(message["update"])

    def _admit(self):
        ticket = parse_qs(self.scope["query_string"].decode("latin-1")).get("ticket", [""])[0]
        try:
            self.session = redeem_ticket(ticket, self.scope["path"])
        except RedisUnavailable:
            return False
        return self.session is not None and self._current_state() is not None

    def _current_state(self):
        session = find_active_session(self.session.pk, self.session.user_id)
        if session is None or session.user.role not in self.roles:
            return None
        return self.snapshot(session.user)

    async def _refresh(self):
        """Check the permission again and send the current state. Return whether to stay connected."""
        state = await database_sync_to_async(self._current_state)()
        if state is None:
            await self.close(code=ACCESS_ENDED)
            return False
        await self.send_json(state)
        if state["type"] == "tracking.ended":
            await self.close()
            return False
        return True

    async def _refresh_regularly(self):
        """Keep an open connection honest.

        It notices an ended session or delivery, and it repairs whatever a lost message left behind.
        """
        try:
            while True:
                await asyncio.sleep(settings.TRACKPULSE_LIVE_REFRESH_SECONDS)
                # Join again. The channel layer drops its members after a day, or when Redis loses its data.
                await self.channel_layer.group_add(self.group, self.channel_name)
                if not await self._refresh():
                    return
        except Exception as exc:
            # Without this check the connection could outlive its permission, so it has to go.
            logger.warning("live_refresh_failed", extra={"error": type(exc).__name__})
            await self.close(code=SERVER_ERROR)


class DeliveryTrackingConsumer(LiveConsumer):
    """Shows a customer where the rider with their order is."""

    roles = (User.Role.CUSTOMER,)

    @property
    def delivery_id(self):
        return self.scope["url_route"]["kwargs"]["delivery_id"]

    @property
    def group(self):
        return delivery_group(self.delivery_id)

    def snapshot(self, user):
        return delivery_snapshot(user, self.delivery_id)

    async def delivery_changed(self, message):
        await self._refresh()


class FleetTrackingConsumer(LiveConsumer):
    """Shows dispatchers where all riders are."""

    roles = (User.Role.DISPATCHER, User.Role.ADMIN)
    group = FLEET_GROUP

    def snapshot(self, user):
        return fleet_snapshot()
