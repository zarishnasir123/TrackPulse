from confluent_kafka import KafkaError, KafkaException, Producer
from django.conf import settings


class PublishError(Exception):
    """Kafka did not confirm that it stored the message."""


class EventProducer:
    """One long-lived Kafka client that sends a message and waits for the real result."""

    def __init__(self, config=None):
        self._config = {
            "bootstrap.servers": settings.KAFKA_BOOTSTRAP_SERVERS,
            "client.id": "trackpulse-outbox-publisher",
            # Confirm a message only after every in-sync replica has it.
            "acks": "all",
            # Keeps the client's own network retries from writing the same message twice.
            "enable.idempotence": True,
            # Report a failure after this time, so that the event can be scheduled for a retry.
            "message.timeout.ms": settings.KAFKA_PUBLISH_TIMEOUT_SECONDS * 1000,
            **(config or {}),
        }
        self._producer = Producer(self._config)

    def publish(self, *, topic, key, value):
        """Return Kafka's confirmation, which holds the partition and offset, or raise PublishError."""
        reports = []
        try:
            self._producer.produce(
                topic, key=key, value=value,
                on_delivery=lambda error, message: reports.append((error, message)),
            )
        except KafkaException as exc:
            raise self._failure(exc.args[0]) from exc
        except BufferError as exc:
            raise PublishError(str(exc)) from exc

        # produce() only puts the message in a local queue. poll() runs the callback once the
        # outcome is known, and message.timeout.ms guarantees that there always is an outcome.
        # The steps are short, because another thread's poll() may already have run our callback.
        while not reports:
            self._producer.poll(0.01)

        error, message = reports[0]
        if error is not None:
            raise self._failure(error)
        return message

    def _failure(self, error: KafkaError):
        """Turn a Kafka error into a PublishError.

        A fatal error disables the client for good. Replace it, or every later event would fail too.
        """
        if error.fatal():
            self._producer = Producer(self._config)
        return PublishError(error.str())
