import json
import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .consumer_groups import CONSUMER_GROUPS
from .idempotency import process_once
from .models import ConsumerFailure
from .schemas import EventValidationError, parse_event

logger = logging.getLogger(__name__)
Status = ConsumerFailure.Status


def find_failure(group, position):
    """Return what earlier attempts left behind for a message, also from before a restart."""
    return ConsumerFailure.objects.filter(consumer_group=group.group_id, **position).first()


def can_retry(failure):
    """A message without an event_id is not a valid event, and reading it again cannot change that."""
    return failure.event_id is not None and failure.attempt_count <= len(settings.KAFKA_CONSUMER_RETRY_SECONDS)


def record_failure(group, position, *, event, key, value, error):
    """Count one failed attempt and plan the next one.

    The handler's own changes are already rolled back. This row is saved separately, so the
    count survives a restart.
    """
    failure, _ = ConsumerFailure.objects.get_or_create(
        consumer_group=group.group_id, **position,
        defaults={
            "message_key": _as_text(key), "message": _as_text(value),
            "event_id": event.event_id if event else None, "event_type": event.event_type if event else "",
        },
    )
    failure.attempt_count += 1
    failure.last_error = f"{type(error).__name__}: {error}"[:2000]
    if can_retry(failure):
        wait = settings.KAFKA_CONSUMER_RETRY_SECONDS[failure.attempt_count - 1]
        failure.next_retry_at = timezone.now() + timedelta(seconds=wait)
    failure.save(update_fields=("attempt_count", "last_error", "next_retry_at", "updated_at"))

    details = {"next_retry_at": failure.next_retry_at} if can_retry(failure) else {}
    logger.warning("event_attempt_failed", extra={**_log_fields(failure), **details, "error": _public_error(failure)})
    return failure


def mark_recovered(failure):
    ConsumerFailure.objects.filter(pk=failure.pk).update(status=Status.RECOVERED, updated_at=timezone.now())


def send_to_dead_letters(group, failure, producer):
    """Publish a failed message to the group's dead letter topic and wait for Kafka's confirmation.

    If the consumer stops before its offset is committed, the failure is published once more.
    Both copies carry the same failure_id.
    """
    producer.publish(topic=group.dlq_topic, key=failure.message_key, value=json.dumps({
        "failure_id": failure.failure_id,
        "event_id": str(failure.event_id) if failure.event_id else None,
        "consumer_group": failure.consumer_group,
        "original_topic": failure.topic,
        "original_partition": failure.partition,
        "original_offset": failure.offset,
        "attempt_count": failure.attempt_count,
        "error": _public_error(failure),
        "failed_at": failure.updated_at.isoformat(),
        "original_event": _as_json(failure.message),
    }))
    ConsumerFailure.objects.filter(pk=failure.pk).update(status=Status.DEAD_LETTERED, updated_at=timezone.now())


@transaction.atomic
def replay_failure(failure_pk, *, actor, reason):
    """Run a dead lettered event again, only for the group that failed, and record who asked and why.

    The event keeps its event_id, so nothing happens twice if the group has handled it since.
    If the handler fails again, everything rolls back and the failure stays dead lettered.
    """
    reason = reason.strip()
    if not reason:
        raise ValueError("A reason is required to replay a failed event.")

    failure = ConsumerFailure.objects.select_for_update().get(pk=failure_pk, status=Status.DEAD_LETTERED)
    outcome = process_once(
        CONSUMER_GROUPS[failure.consumer_group], parse_event(failure.message),
        topic=failure.topic, partition=failure.partition, offset=failure.offset,
    )
    failure.status = Status.REPLAYED
    failure.replayed_at, failure.replayed_by, failure.replay_reason = timezone.now(), actor, reason
    failure.save(update_fields=("status", "replayed_at", "replayed_by", "replay_reason", "updated_at"))
    logger.info("event_replayed", extra=_log_fields(failure))
    return outcome


def _public_error(failure):
    """The error as it may appear in logs and in Kafka.

    Only our own validation messages are free of personal data. For any other error the name is
    enough there. Administrators see the full text in the failure's row.
    """
    name, _, detail = failure.last_error.partition(": ")
    return detail if name == EventValidationError.__name__ else name


def _as_text(raw):
    """Decode whatever Kafka delivered. PostgreSQL cannot store NUL characters in text."""
    return (raw or b"").decode("utf-8", errors="replace").replace("\x00", "")


def _as_json(text):
    try:
        return json.loads(text)
    except ValueError:
        return text


def _log_fields(failure):
    return {
        "consumer_group": failure.consumer_group, "event_id": failure.event_id, "event_type": failure.event_type,
        "topic": failure.topic, "partition": failure.partition, "offset": failure.offset,
        "attempt_count": failure.attempt_count,
    }
