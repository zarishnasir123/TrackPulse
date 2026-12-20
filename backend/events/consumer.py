import logging

from confluent_kafka import Consumer, KafkaException
from django.conf import settings
from django.db import InterfaceError, OperationalError, close_old_connections
from django.utils import timezone

from .errors import DependencyUnavailable
from .failures import can_retry, find_failure, mark_recovered, record_failure, send_to_dead_letters
from .idempotency import Outcome, process_once
from .models import ConsumerFailure
from .producer import EventProducer, PublishError
from .schemas import EventValidationError, parse_event

logger = logging.getLogger(__name__)

# How long to wait when PostgreSQL, Redis or the dead letter topic is unavailable.
OUTAGE_RETRY_SECONDS = 5


class EventProcessingError(Exception):
    """A message could not be handled. Its offset is not committed, so it is read again."""


class EventConsumer:
    """One member of a consumer group. It commits a message only once the message has an outcome:
    handled, a duplicate, of no interest to this group, or safely stored in the dead letter topic.
    """

    def __init__(self, group, stop, config=None):
        self.group = group
        self._stop = stop
        self._dead_letter_producer = None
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
        """Take at most one message to its outcome and return whether there was one.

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
            event, error = parse_event(message.value()), None
        except EventValidationError as exc:
            event, error = None, exc

        outcome = self._resolve(message, position, event, error)
        if outcome is None:
            return False
        self._commit(message)
        logger.info(outcome.value, extra={
            "consumer_group": self.group.group_id, **position,
            **({"event_type": event.event_type, "event_id": event.event_id, "message_key": event.aggregate_id}
               if event else {}),
        })
        return True

    def close(self):
        """Leave the group, so that the other members take over the partitions right away."""
        self._consumer.close()

    def _resolve(self, message, position, event, error):
        """Try a message until it has an outcome. Return None if a stop was requested before that."""
        if self.group.dlq_topic is None:
            return self._handle_or_stop(position, event, error)

        while not self._stop.requested:
            try:
                outcome, wait = self._attempt(message, position, event, error)
            except (DependencyUnavailable, OperationalError, InterfaceError) as exc:
                # The event is fine, so an outage does not count as an attempt. It only has to wait.
                logger.warning("consumer_dependency_unavailable", extra={
                    "consumer_group": self.group.group_id, "error": type(exc).__name__, **position,
                })
                # A broken database connection does not heal, so the next attempt needs a new one.
                close_old_connections()
                outcome, wait = None, OUTAGE_RETRY_SECONDS
            if outcome is not None:
                return outcome
            self._stop.wait(wait)
        return None

    def _attempt(self, message, position, event, error):
        """Make one attempt. Return its outcome, or None and the seconds until the next attempt."""
        failure = find_failure(self.group, position)
        if failure is not None and failure.status in (
            ConsumerFailure.Status.DEAD_LETTERED, ConsumerFailure.Status.REPLAYED,
        ):
            return Outcome.DEAD_LETTERED, 0

        if failure is None or can_retry(failure):
            if failure is not None:
                wait = (failure.next_retry_at - timezone.now()).total_seconds()
                if wait > 0:
                    return None, wait
            try:
                if error is not None:
                    raise error
                outcome = process_once(self.group, event, **position)
            except DependencyUnavailable:
                raise
            except Exception as exc:
                failure = record_failure(
                    self.group, position, event=event, key=message.key(), value=message.value(), error=exc,
                )
                if can_retry(failure):
                    return None, 0
            else:
                if failure is not None:
                    mark_recovered(failure)
                return outcome, 0

        try:
            if self._dead_letter_producer is None:
                self._dead_letter_producer = EventProducer({"client.id": "trackpulse-dead-letters"})
            send_to_dead_letters(self.group, failure, self._dead_letter_producer)
        except PublishError as exc:
            # The message is not stored anywhere safe yet, so its offset must wait.
            logger.error("dead_letter_publish_failed", extra={
                "consumer_group": self.group.group_id, "error": str(exc), **position,
            })
            return None, OUTAGE_RETRY_SECONDS
        return Outcome.DEAD_LETTERED, 0

    def _handle_or_stop(self, position, event, error):
        """For groups without a dead letter topic: never skip a message, stop instead."""
        try:
            if error is not None:
                raise error
            return process_once(self.group, event, **position)
        except Exception as exc:
            # Validation messages are safe to show. Other errors could contain personal data.
            reason = str(exc).rstrip(".") if isinstance(exc, EventValidationError) else type(exc).__name__
            logger.error("event_processing_failed", extra={
                "consumer_group": self.group.group_id, "error": reason, **position,
            })
            raise EventProcessingError("{topic} partition {partition} offset {offset} ({reason})".format(
                reason=reason, **position,
            )) from exc

    def _commit(self, message):
        try:
            self._consumer.commit(message=message, asynchronous=False)
        except KafkaException as exc:
            # Nothing is skipped: the event already has its outcome. Usually the partition just moved
            # to another member, which reads the message again and recognises it as a duplicate.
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
