"""Direct publishing for readings that a newer one replaces within seconds.

A lost GPS reading does no harm, because the next one follows. A lost business event would, so
those always go through the outbox, where they commit together with the business change.
"""
import json
import logging
from functools import lru_cache

from django.conf import settings

from .event_types import TELEMETRY_EVENTS
from .producer import EventProducer, PublishError
from .routing import route_event

logger = logging.getLogger(__name__)


def publish_telemetry(event):
    """Send an event to Kafka without saving it first, and return Kafka's confirmation.

    Raise PublishError when Kafka does not confirm in time. Queuing the message is not enough,
    because the caller is about to tell the rider's phone that the reading was accepted.
    """
    if event.event_type not in TELEMETRY_EVENTS:
        raise ValueError(f"'{event.event_type}' is a business event and must be saved to the outbox.")
    route = route_event(event)
    try:
        return _shared_producer().publish(topic=route.topic, key=route.key, value=json.dumps(event.to_dict()))
    except PublishError as exc:
        logger.warning("telemetry_publish_failed", extra={
            "event_id": event.event_id, "event_type": event.event_type,
            "topic": route.topic, "message_key": route.key, "error": str(exc),
        })
        raise


@lru_cache(maxsize=1)
def _shared_producer():
    """Keep one client per process. Connecting to Kafka for every request would be far too slow."""
    return EventProducer({
        "client.id": "trackpulse-telemetry",
        "message.timeout.ms": settings.KAFKA_TELEMETRY_TIMEOUT_SECONDS * 1000,
    })
