import logging
from time import sleep

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import OperationalError, close_old_connections

from dispatch.engine import DispatchEngine


logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Process due automatic dispatch jobs in a separate worker."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Process at most one search and exit.")

    def handle(self, *args, **options):
        engine = DispatchEngine()
        if options["once"]:
            searched = engine.process_next()
            self.stdout.write("Dispatch search processed." if searched else "No dispatch search due.")
            return

        self.stdout.write("Dispatch worker started.")
        try:
            while True:
                close_old_connections()
                try:
                    searched = engine.process_next()
                except OperationalError:
                    logger.warning("Dispatch database connection interrupted. Retrying.")
                    searched = False
                if not searched:
                    sleep(settings.TRACKPULSE_DISPATCH_POLL_SECONDS)
        except KeyboardInterrupt:
            self.stdout.write("Dispatch worker stopped.")
        finally:
            close_old_connections()
