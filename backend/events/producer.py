from confluent_kafka import KafkaException, Producer
from django.conf import settings

PRODUCER_CONFIG = {
    "client.id": "trackpulse-outbox-publisher",
    # Confirm a message only after every in-sync replica has it.
    "acks": "all",
    # Keeps the client's own network retries from writing the same message twice.
    "enable.idempotence": True,
    # Report a failure after this time. The event then stays pending and is tried again.
    "message.timeout.ms": 10_000,
}


class PublishError(Exception):
    """Kafka did not confirm that it stored the message."""


class EventProducer:
    """One long-lived Kafka client that sends a message and waits for the real result."""

    def __init__(self, config=None):
        self._producer = Producer({
            "bootstrap.servers": settings.KAFKA_BOOTSTRAP_SERVERS,
            **PRODUCER_CONFIG,
            **(config or {}),
        })

    def publish(self, *, topic, key, value):
        """Return Kafka's confirmation, which holds the partition and offset, or raise PublishError."""
        reports = []
        try:
            self._producer.produce(
                topic, key=key, value=value,
                on_delivery=lambda error, message: reports.append((error, message)),
            )
        except (BufferError, KafkaException) as exc:
            raise PublishError(str(exc)) from exc

        # produce() only puts the message in a local queue. poll() runs the callback once the
        # outcome is known, and message.timeout.ms guarantees that there always is an outcome.
        while not reports:
            self._producer.poll(0.2)

        error, message = reports[0]
        if error is not None:
            raise PublishError(error.str())
        return message
