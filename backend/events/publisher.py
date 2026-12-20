import json
import logging
import random
from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from .models import OutboxEvent
from .producer import PublishError

logger = logging.getLogger(__name__)
Status = OutboxEvent.Status


def publish_next_event(producer):
    """Claim one event, send it and save the result. Return the event, or None when none is ready.

    No database transaction stays open while Kafka answers. If the worker dies after Kafka
    confirms but before the result is saved, another worker sends the same event again once
    the lease ends. Consumers must therefore skip an event_id they have already handled.
    """
    event = claim_next_event()
    if event is None:
        return None

    try:
        confirmation = producer.publish(
            topic=event.topic, key=event.message_key, value=json.dumps(event.payload),
        )
    except PublishError as exc:
        _save_failure(event, str(exc))
        return event

    if _save_result(event, status=Status.PUBLISHED, published_at=timezone.now(), last_error=""):
        logger.info("outbox_event_published", extra={
            **_log_fields(event), "partition": confirmation.partition(), "offset": confirmation.offset(),
        })
    return event


def claim_next_event():
    """Give the calling worker the oldest event that is ready, or None.

    Locked rows are skipped, so workers that ask at the same moment get different events.
    The row lock lasts only for this short transaction. After it, the claim token and the
    lease protect the event while the worker talks to Kafka.
    """
    while True:
        with transaction.atomic():
            now = timezone.now()
            event = _ready_events(now).select_for_update(skip_locked=True).first()
            if event is None:
                return None

            previous_status = event.status
            can_try_again = event.attempt_count < settings.KAFKA_PUBLISH_MAX_ATTEMPTS
            if can_try_again:
                event.status = Status.PROCESSING
                event.attempt_count += 1
                event.claim_token = uuid4()
                event.lease_expires_at = now + timedelta(seconds=settings.KAFKA_PUBLISH_LEASE_SECONDS)
            else:
                # The worker that made the last allowed attempt never reported back.
                event.status = Status.FAILED
                event.last_error = "The worker stopped during the last allowed attempt."
                event.claim_token = event.lease_expires_at = None
            event.save(update_fields=("status", "attempt_count", "claim_token", "lease_expires_at", "last_error"))

        if can_try_again:
            logger.info("outbox_event_claimed", extra={
                **_log_fields(event), "previous_status": previous_status, "lease_expires_at": event.lease_expires_at,
            })
            return event
        logger.error("outbox_event_failed", extra={**_log_fields(event), "error": event.last_error})


def retry_delay(attempt):
    """Double the wait after every failed attempt, up to a limit.

    The random extra time spreads out events that failed together.
    """
    seconds = min(
        settings.KAFKA_PUBLISH_RETRY_SECONDS * 2 ** (attempt - 1), settings.KAFKA_PUBLISH_RETRY_MAX_SECONDS,
    )
    return timedelta(seconds=seconds * random.uniform(1, 1.2))


def _ready_events(now):
    """Return events that may be sent now, oldest first.

    An event waits while an earlier one with the same topic and key is unresolved, so
    "order.cancelled" can never overtake "order.created". Events of one key are saved while
    their order or delivery row is locked, so their IDs already follow the business order.
    """
    due = Q(status__in=(Status.PENDING, Status.RETRY_SCHEDULED), next_retry_at__lte=now)
    abandoned = Q(status=Status.PROCESSING, lease_expires_at__lte=now)
    unresolved = OutboxEvent.objects.exclude(status=Status.PUBLISHED)
    earlier_with_same_key = unresolved.filter(
        topic=OuterRef("topic"), message_key=OuterRef("message_key"), pk__lt=OuterRef("pk"),
    )
    return unresolved.filter(due | abandoned).filter(~Exists(earlier_with_same_key)).order_by("pk")


def _save_failure(event, error):
    if event.attempt_count >= settings.KAFKA_PUBLISH_MAX_ATTEMPTS:
        if _save_result(event, status=Status.FAILED, last_error=error):
            logger.error("outbox_event_failed", extra={**_log_fields(event), "error": error})
        return

    next_retry_at = timezone.now() + retry_delay(event.attempt_count)
    if _save_result(event, status=Status.RETRY_SCHEDULED, next_retry_at=next_retry_at, last_error=error):
        logger.warning("outbox_event_retry_scheduled", extra={
            **_log_fields(event), "next_retry_at": next_retry_at, "error": error,
        })


def _save_result(event, **changes):
    """Update the event only while this worker still owns it. Return whether it did."""
    owned = OutboxEvent.objects.filter(
        pk=event.pk, status=Status.PROCESSING,
        claim_token=event.claim_token, lease_expires_at__gt=timezone.now(),
    )
    if not owned.update(claim_token=None, lease_expires_at=None, **changes):
        logger.warning("outbox_claim_lost", extra=_log_fields(event))
        return False
    for name, value in changes.items():
        setattr(event, name, value)
    return True


def _log_fields(event):
    return {
        "event_id": event.event_id, "event_type": event.event_type, "topic": event.topic,
        "message_key": event.message_key, "attempt_count": event.attempt_count,
    }
