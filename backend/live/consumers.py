import asyncio
import logging
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.conf import settings

from accounts.authentication import find_active_session
from accounts.models import User
from core.redis_client import RedisUnavailable

from .broadcast import FLEET_GROUP, OPERATIONS_GROUP, delivery_group, user_group
from .snapshots import delivery_snapshot, fleet_snapshot, updates_snapshot
from .tickets import redeem_ticket

logger = logging.getLogger(__name__)

# Close codes from 4000 on are free for applications. The browser then has to ask for a new ticket.
ACCESS_ENDED = 4401
SERVER_ERROR = 1011


class LiveConsumer(AsyncJsonWebsocketConsumer):
    """One open browser connection. It passes on what arrives in its groups.

    Not to be confused with the Kafka consumers in the events app: those read topics in a worker,
    this one lives in the web server for as long as the page is open.
    """

    roles = ()
    session = None
    refreshing = None
    joined = ()

    def live_groups(self, user):
        """Return the names of the groups whose messages this user gets."""
        raise NotImplementedError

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
        self.joined = self.live_groups(self.session.user)
        await self._join()
        await self.accept()
        # The snapshot is read after joining the groups, so an update in between cannot get lost.
        if await self._refresh():
            self.refreshing = asyncio.create_task(self._refresh_regularly())

    async def disconnect(self, code):
        for group in self.joined:
            await self.channel_layer.group_discard(group, self.channel_name)

    async def _join(self):
        for group in self.joined:
            await self.channel_layer.group_add(group, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None):
        """Ignore whatever the browser sends. Everything it may ask for has an HTTP API."""

    async def location_update(self, message):
        await self.send_json(message["update"])

    async def state_changed(self, message):
        await self._refresh()

    def _admit(self):
        ticket = parse_qs(self.scope["query_string"].decode("latin-1")).get("ticket", [""])[0]
        try:
            self.session = redeem_ticket(ticket, self.scope["path"])
        except RedisUnavailable:
            return False
        return self.session is not None and self._current_state() is not None

    def _current_state(self):
        session = find_active_session(self.session.pk, self.session.user_id)
        if session is None or session.user.role not in self.roles or session.user.role != self.session.user.role:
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
                await self._join()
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

    def live_groups(self, user):
        return [delivery_group(self.delivery_id)]

    def snapshot(self, user):
        return delivery_snapshot(user, self.delivery_id)


class FleetTrackingConsumer(LiveConsumer):
    """Shows dispatchers where all riders are."""

    roles = (User.Role.DISPATCHER, User.Role.ADMIN)

    def live_groups(self, user):
        return [FLEET_GROUP, OPERATIONS_GROUP]

    def snapshot(self, user):
        return fleet_snapshot()

    async def operations_changed(self, message):
        """A rider may be reserved, assigned or free now. Their positions alone do not tell."""
        if message["update"]["topic"] != "analytics":
            await self._refresh()


class UpdatesConsumer(LiveConsumer):
    """Keeps every page of a signed-in user current: new notifications, and changed numbers for dispatchers."""

    roles = tuple(User.Role)

    def live_groups(self, user):
        groups = [user_group(user.pk)]
        if user.role in FleetTrackingConsumer.roles:
            groups.append(OPERATIONS_GROUP)
        return groups

    def snapshot(self, user):
        return updates_snapshot(user)

    async def notification_created(self, message):
        await self.send_json(message["update"])

    async def operations_changed(self, message):
        await self.send_json(message["update"])
