from django.db import transaction

from .models import OutboxEvent
from .routing import route_event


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
