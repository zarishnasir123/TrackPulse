from contextlib import asynccontextmanager
from unittest.mock import patch

from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator

from config.asgi import application
from orders.tests.test_delivery_integration import DeliveryScenario


class LiveScenario(DeliveryScenario):
    """A delivery scenario whose people can also open WebSocket connections."""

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
