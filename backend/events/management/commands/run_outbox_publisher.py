import logging
import signal
from time import monotonic, sleep

from django.core.management.base import BaseCommand, CommandError
from django.db import OperationalError, close_old_connections

from events.producer import EventProducer, PublishError
from events.publisher import publish_next_event


logger = logging.getLogger(__name__)

POLL_SECONDS = 1
RETRY_SECONDS = 5


class Command(BaseCommand):
    help = "Publish saved outbox events to Kafka. Run only one publisher at a time."

    stopping = False

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Publish the events waiting now and exit.")

    def handle(self, *args, **options):
        producer = EventProducer()
        if options["once"]:
            self.publish_waiting_events(producer)
            return

        previous_handlers = {
            signum: signal.signal(signum, self.request_stop) for signum in (signal.SIGINT, signal.SIGTERM)
        }
        self.stdout.write("Outbox publisher started.")
        try:
            while not self.stopping:
                close_old_connections()
                self.pause(self.publish_one(producer))
        except KeyboardInterrupt:
            # Second Ctrl+C: the event in flight stays pending and is sent again on the next run.
            pass
        finally:
            for signum, handler in previous_handlers.items():
                signal.signal(signum, handler)
            close_old_connections()
        self.stdout.write("Outbox publisher stopped.")

    def publish_waiting_events(self, producer):
        published = 0
        try:
            while publish_next_event(producer) is not None:
                published += 1
        except PublishError as exc:
            raise CommandError(f"Published {published} events, then Kafka failed: {exc}") from exc
        self.stdout.write(f"Published {published} events.")

    def publish_one(self, producer):
        """Publish one event and return how many seconds to wait before looking again."""
        try:
            event = publish_next_event(producer)
        except PublishError:
            return RETRY_SECONDS
        except OperationalError:
            logger.warning("Outbox database connection interrupted. Retrying.")
            return RETRY_SECONDS
        return POLL_SECONDS if event is None else 0

    def pause(self, seconds):
        """Wait in short steps, so a stop request does not have to wait for the full delay."""
        deadline = monotonic() + seconds
        while not self.stopping and monotonic() < deadline:
            sleep(0.2)

    def request_stop(self, signum, frame):
        """Finish the current event first. A second Ctrl+C stops immediately."""
        self.stopping = True
        signal.signal(signal.SIGINT, signal.default_int_handler)
        self.stdout.write("Stopping after the current event.")
