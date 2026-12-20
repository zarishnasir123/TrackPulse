from enum import StrEnum

from django.db import transaction

from .event_types import TELEMETRY_EVENTS
from .models import ProcessedEvent


class Outcome(StrEnum):
    HANDLED = "event_handled"
    DUPLICATE = "event_duplicate"
    STALE = "event_stale"
    SKIPPED = "event_skipped"
    DEAD_LETTERED = "event_dead_lettered"


def process_once(group, event, *, topic, partition, offset):
    """Run the group's handler for an event, unless the group has already done so.

    The handler's database changes and the ProcessedEvent row commit together. If the handler
    fails, both roll back and the event can be tried again. If two workers get the same event
    at once, the second waits at the unique constraint and then sees a duplicate.

    This protects database work only. An email or SMS cannot be rolled back, so a handler
    must not send one directly.
    """
    handler = group.handlers.get(event.event_type)
    if handler is None:
        return Outcome.SKIPPED
    if event.event_type in TELEMETRY_EVENTS:
        # One row per GPS reading would be too much. The handler compares readings and tells the outcome.
        return handler(event)

    with transaction.atomic():
        _, is_new = ProcessedEvent.objects.get_or_create(
            consumer_group=group.group_id,
            event_id=event.event_id,
            defaults={"topic": topic, "partition": partition, "offset": offset},
        )
        if not is_new:
            return Outcome.DUPLICATE
        handler(event)
    return Outcome.HANDLED
