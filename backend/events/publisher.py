import json
import logging

from django.db.models import F
from django.utils import timezone

from .models import OutboxEvent
from .producer import PublishError

logger = logging.getLogger(__name__)


def publish_next_event(producer):
    """Publish the oldest pending event and return it, or return None when nothing is waiting.

    No database transaction stays open while Kafka answers. If the process dies after Kafka
    confirms but before the row is updated, the same event is sent again on the next run.
    Consumers must therefore skip an event_id they have already handled.
    """
    event = OutboxEvent.objects.filter(status=OutboxEvent.Status.PENDING).order_by("id").first()
    if event is None:
        return None

    try:
        confirmation = producer.publish(
            topic=event.topic, key=event.message_key, value=json.dumps(event.payload),
        )
    except PublishError as exc:
        _record_attempt(event, last_error=str(exc))
        logger.warning("outbox_event_publish_failed", extra={**_log_fields(event), "error": str(exc)})
        raise

    _record_attempt(
        event, status=OutboxEvent.Status.PUBLISHED, published_at=timezone.now(), last_error="",
    )
    logger.info("outbox_event_published", extra={
        **_log_fields(event), "partition": confirmation.partition(), "offset": confirmation.offset(),
    })
    return event


def _record_attempt(event, **changes):
    OutboxEvent.objects.filter(pk=event.pk).update(attempt_count=F("attempt_count") + 1, **changes)


def _log_fields(event):
    return {
        "event_id": event.event_id, "event_type": event.event_type,
        "topic": event.topic, "message_key": event.message_key,
    }
