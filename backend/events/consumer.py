import logging

from confluent_kafka import Consumer, KafkaException
from django.conf import settings

from .idempotency import process_once
from .schemas import EventValidationError, parse_event

logger = logging.getLogger(__name__)


class EventProcessingError(Exception):
    """A message could not be handled. Its offset is not committed, so it is read again."""


class EventConsumer:
    """One member of a consumer group. It commits a message only after the message was handled."""

    def __init__(self, group, config=None):
        self.group = group
        self._consumer = Consumer({
            "bootstrap.servers": settings.KAFKA_BOOTSTRAP_SERVERS,
            "group.id": group.group_id,
            # A group without a saved position starts at the oldest message Kafka still has.
            "auto.offset.reset": "earliest",
            # Kafka must not save the position by itself, because it cannot know if we succeeded.
            "enable.auto.commit": False,
            **(config or {}),
        })
        self._consumer.subscribe(
            group.topics, on_assign=self._log_partitions("partitions_assigned"),
            on_revoke=self._log_partitions("partitions_revoked"),
        )

    def process_next(self, timeout=1.0):
        """Handle at most one message and return whether there was one.

        The offset is committed only after the database work, or after the event turned out to be
        a duplicate. If the process stops in between, the event arrives again and is recognised.
        """
        message = self._consumer.poll(timeout)
        if message is None:
            return False
        if message.error():
            if message.error().fatal():
                raise KafkaException(message.error())
            logger.warning("kafka_consumer_error", extra={
                "consumer_group": self.group.group_id, "error": message.error().str(),
            })
            return False

        position = {"topic": message.topic(), "partition": message.partition(), "offset": message.offset()}
        try:
            event = parse_event(message.value())
            outcome = process_once(self.group, event, **position)
        except Exception as exc:
            # Validation messages are safe to show. Other errors could contain personal data.
            reason = str(exc).rstrip(".") if isinstance(exc, EventValidationError) else type(exc).__name__
            logger.error("event_processing_failed", extra={
                "consumer_group": self.group.group_id, "error": reason, **position,
            })
            raise EventProcessingError(
                f"{message.topic()} partition {message.partition()} offset {message.offset()} ({reason})"
            ) from exc

        self._commit(message)
        logger.info(outcome.value, extra={
            "consumer_group": self.group.group_id, "event_type": event.event_type, "event_id": event.event_id,
            "message_key": event.aggregate_id, **position,
        })
        return True

    def close(self):
        """Leave the group, so that the other members take over the partitions right away."""
        self._consumer.close()

    def _commit(self, message):
        try:
            self._consumer.commit(message=message, asynchronous=False)
        except KafkaException as exc:
            # Nothing is skipped: the event is already applied. Usually the partition just moved to
            # another member, which reads the message again and recognises it as a duplicate.
            logger.warning("offset_commit_failed", extra={
                "consumer_group": self.group.group_id, "topic": message.topic(),
                "partition": message.partition(), "offset": message.offset(), "error": str(exc),
            })

    def _log_partitions(self, name):
        def callback(consumer, partitions):
            logger.info(name, extra={
                "consumer_group": self.group.group_id,
                "partitions": sorted(f"{partition.topic}[{partition.partition}]" for partition in partitions),
            })
        return callback
