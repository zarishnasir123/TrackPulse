from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from events.consumer import EventConsumer, EventProcessingError
from events.consumer_groups import CONSUMER_GROUPS
from events.worker import GracefulStop


class Command(BaseCommand):
    help = "Read events from Kafka as one member of a consumer group. Start it again to add a member."

    def add_arguments(self, parser):
        parser.add_argument("--group", required=True, choices=sorted(CONSUMER_GROUPS), help="Consumer group to join.")

    def handle(self, *args, **options):
        group = CONSUMER_GROUPS[options["group"]]
        with GracefulStop(self.stdout) as stop:
            consumer = EventConsumer(group, stop)
            try:
                self.stdout.write(f"Consumer started in group {group.group_id}.")
                while not stop.requested:
                    if not consumer.process_next():
                        # Release the database connection only when there is nothing to do. Opening a
                        # new one for every message would take far longer than handling the message.
                        close_old_connections()
            except EventProcessingError as exc:
                raise CommandError(f"Stopped at {exc}. It is read again after a restart.") from exc
            finally:
                consumer.close()
                close_old_connections()
        self.stdout.write("Consumer stopped.")
