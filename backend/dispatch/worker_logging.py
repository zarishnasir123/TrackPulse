import json
import logging
from datetime import UTC, datetime


class DispatchLogFormatter(logging.Formatter):
    fields = (
        "dispatch_job_id", "dispatch_attempt_id", "rider_profile_id", "reservation_id", "offer_id",
        "previous_status", "next_retry_at", "deadline_at", "lease_expires_at", "conflict_code",
        "delivery_id", "new_status", "exception_id", "resolution_action",
        "event_id", "event_type", "topic", "message_key", "partition", "offset", "attempt_count", "error",
        "consumer_group", "partitions", "order_id", "customer_id",
    )

    def format(self, record):
        event = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            # Tells several workers apart when their logs are read together.
            "process": record.process,
            "event": record.getMessage(),
        }
        event.update({name: getattr(record, name) for name in self.fields if hasattr(record, name)})
        return json.dumps(event, default=str)
