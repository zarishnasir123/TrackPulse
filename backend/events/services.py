import logging
from functools import partial

from django.db import transaction
from django.utils import timezone

from .models import OutboxEvent, OutboxIntervention
from .routing import route_event

logger = logging.getLogger(__name__)


def save_to_outbox(event):
    """Store an event in the caller's transaction, so both commit or roll back together.

    Outside a transaction the business change could commit without its event,
    which is the problem the outbox exists to prevent.
    """
    if not transaction.get_connection().in_atomic_block:
        raise transaction.TransactionManagementError(
            "save_to_outbox() must run inside the transaction of the business change."
        )

    route = route_event(event)
    return OutboxEvent.objects.create(
        event_id=event.event_id,
        event_type=event.event_type,
        event_version=event.event_version,
        aggregate_type=event.aggregate_type,
        aggregate_id=event.aggregate_id,
        topic=route.topic,
        message_key=route.key,
        payload=event.to_dict(),
    )


@transaction.atomic
def retry_failed_events(event_ids, *, actor, reason):
    """Give failed events a fresh set of attempts and record who asked and why.

    The event itself does not change, so its event_id stays the same for consumers.
    Return the number of events that were failed and are pending again.
    """
    reason = reason.strip()
    if not reason:
        raise ValueError("A reason is required to retry failed events.")

    events = list(
        OutboxEvent.objects.select_for_update()
        .filter(pk__in=event_ids, status=OutboxEvent.Status.FAILED)
        .order_by("pk")
    )
    OutboxIntervention.objects.bulk_create(
        OutboxIntervention(event=event, actor=actor, reason=reason) for event in events
    )
    OutboxEvent.objects.filter(pk__in=[event.pk for event in events]).update(
        status=OutboxEvent.Status.PENDING, attempt_count=0, next_retry_at=timezone.now(),
    )
    for event in events:
        transaction.on_commit(partial(logger.info, "outbox_event_retry_requested", extra={
            "event_id": event.event_id, "event_type": event.event_type,
            "topic": event.topic, "message_key": event.message_key,
        }), robust=True)
    return len(events)
