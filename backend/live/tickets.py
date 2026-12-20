"""One-time tickets that open a WebSocket.

A browser cannot send an Authorization header with a WebSocket, and a JWT in the URL could end up in
a log file. So the page asks for a ticket over HTTP first, with its normal access token. The ticket
goes into the URL instead. It is worthless after one use or after a few seconds.
"""
import json
import secrets
from hashlib import sha256

from django.conf import settings

from accounts.authentication import find_active_session
from core import redis_client
from core.redis_client import redis_outage_reported


@redis_outage_reported()
def issue_ticket(session, path):
    """Return a ticket that opens one connection, to this path only and on behalf of this session."""
    ticket = secrets.token_urlsafe(32)
    redis_client.get_redis().set(
        _key(ticket),
        json.dumps({"session_id": str(session.pk), "user_id": session.user_id, "path": path}),
        ex=settings.TRACKPULSE_LIVE_TICKET_SECONDS,
    )
    return ticket


@redis_outage_reported()
def redeem_ticket(ticket, path):
    """Return the session behind a ticket, or None if the ticket does not open this path (any more)."""
    # GETDEL reads and deletes in one step, so two connections can never share a ticket.
    stored = redis_client.get_redis().getdel(_key(ticket))
    if stored is None:
        return None
    ticket_data = json.loads(stored)
    if ticket_data["path"] != path:
        return None
    return find_active_session(ticket_data["session_id"], ticket_data["user_id"])


def _key(ticket):
    # Redis only gets a hash, so whoever can read Redis still cannot use a ticket.
    return f"live:ticket:{sha256(ticket.encode()).hexdigest()}"
