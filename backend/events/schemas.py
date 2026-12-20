import json
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from .event_types import AggregateType, EventType


class EventValidationError(ValueError):
    """The event does not match the structure that consumers rely on."""


@dataclass(frozen=True)
class PayloadSchema:
    version: int
    # The exact type of every field, or a tuple of types if there is more than one.
    fields: dict[str, type | tuple[type, ...]]


DELIVERY_FIELDS = {"delivery_id": int, "order_id": int, "customer_id": int, "rider_id": int}

# Only the listed fields are accepted, so a password, token or OTP cannot slip into an event.
# Raise the version when a change to the fields would break existing consumers.
PAYLOAD_SCHEMAS = {
    EventType.ORDER_CREATED: PayloadSchema(version=1, fields={"order_id": int, "customer_id": int}),
    EventType.ORDER_CANCELLED: PayloadSchema(version=1, fields={"order_id": int, "customer_id": int}),
    EventType.ASSIGNMENT_OFFERED: PayloadSchema(
        version=1, fields={"offer_id": str, "delivery_id": int, "order_id": int, "rider_id": int},
    ),
    EventType.DISPATCH_ESCALATED: PayloadSchema(
        version=1, fields={"dispatch_job_id": int, "delivery_id": int, "order_id": int, "reason": str},
    ),
    EventType.DELIVERY_ASSIGNED: PayloadSchema(version=1, fields=DELIVERY_FIELDS),
    EventType.DELIVERY_PICKED_UP: PayloadSchema(version=1, fields=DELIVERY_FIELDS),
    EventType.DELIVERY_DELIVERED: PayloadSchema(version=1, fields=DELIVERY_FIELDS),
    EventType.RIDER_LOCATION_UPDATED: PayloadSchema(
        version=2, fields={
            "rider_id": int, "latitude": float, "longitude": float,
            "accuracy_meters": (float, type(None)), "received_at": str,
        },
    ),
}


@dataclass(frozen=True)
class DomainEvent:
    """The standard envelope around one business fact."""

    event_id: UUID
    event_type: EventType
    event_version: int
    occurred_at: datetime
    source: str
    aggregate_type: AggregateType
    aggregate_id: str
    payload: dict

    def to_dict(self):
        """Return the JSON-ready message that consumers will receive."""
        return {
            "event_id": str(self.event_id),
            "event_type": self.event_type.value,
            "event_version": self.event_version,
            "occurred_at": self.occurred_at.isoformat(timespec="microseconds").replace("+00:00", "Z"),
            "source": self.source,
            "aggregate_type": self.aggregate_type.value,
            "aggregate_id": self.aggregate_id,
            "payload": dict(self.payload),
        }


def parse_event(value):
    """Rebuild an event from a Kafka message, or raise EventValidationError."""
    try:
        data = json.loads(value)
        event = DomainEvent(
            event_id=UUID(data["event_id"]),
            event_type=EventType(data["event_type"]),
            event_version=data["event_version"],
            occurred_at=datetime.fromisoformat(data["occurred_at"]),
            source=data["source"],
            aggregate_type=AggregateType(data["aggregate_type"]),
            aggregate_id=data["aggregate_id"],
            payload=dict(data["payload"]),
        )
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise EventValidationError("The message is not a valid event envelope.") from exc

    schema = validate_payload(event.event_type, event.payload)
    if event.event_version != schema.version:
        raise EventValidationError(f"Version {event.event_version} of '{event.event_type}' is not supported.")
    return event


def validate_payload(event_type, payload):
    """Check a payload against its schema and return that schema.

    Error messages name the fields but never include their values.
    """
    schema = PAYLOAD_SCHEMAS.get(event_type)
    if schema is None:
        raise EventValidationError(f"No payload schema is defined for '{event_type}'.")

    missing = sorted(schema.fields.keys() - payload.keys())
    unexpected = sorted(payload.keys() - schema.fields.keys())
    if missing or unexpected:
        raise EventValidationError(
            f"Invalid '{event_type}' payload: missing fields {missing}, unexpected fields {unexpected}."
        )

    for name, expected in schema.fields.items():
        allowed = expected if isinstance(expected, tuple) else (expected,)
        # Compare exact types: isinstance() would accept True as an int.
        if type(payload[name]) not in allowed:
            names = " or ".join(allowed_type.__name__ for allowed_type in allowed)
            raise EventValidationError(f"Invalid '{event_type}' payload: {name} must be {names}.")
    return schema
