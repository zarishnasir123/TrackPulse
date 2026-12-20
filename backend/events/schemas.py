from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from .event_types import AggregateType, EventType


class EventValidationError(ValueError):
    """The event does not match the structure that consumers rely on."""


@dataclass(frozen=True)
class PayloadSchema:
    version: int
    fields: dict[str, type]


# Only the listed fields are accepted, so a password, token or OTP cannot slip into an event.
# Raise the version when a change to the fields would break existing consumers.
PAYLOAD_SCHEMAS = {
    EventType.ORDER_CREATED: PayloadSchema(version=1, fields={"order_id": int, "customer_id": int}),
    EventType.ORDER_CANCELLED: PayloadSchema(version=1, fields={"order_id": int, "customer_id": int}),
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

    for name, expected_type in schema.fields.items():
        # Compare exact types: isinstance() would accept True as an int.
        if type(payload[name]) is not expected_type:
            raise EventValidationError(f"Invalid '{event_type}' payload: {name} must be {expected_type.__name__}.")
    return schema
