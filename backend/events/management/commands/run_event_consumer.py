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
        if not group.handlers:
            raise CommandError(f"{group.group_id} has no handlers yet. Running it would mark its events as done.")

        consumer = EventConsumer(group)
        try:
            with GracefulStop(self.stdout) as stop:
                self.stdout.write(f"Consumer started in group {group.group_id}.")
                while not stop.requested:
                    close_old_connections()
                    consumer.process_next()
        except EventProcessingError as exc:
            raise CommandError(f"Stopped at {exc}. It is read again after a restart.") from exc
        finally:
            consumer.close()
            close_old_connections()
        self.stdout.write("Consumer stopped.")
