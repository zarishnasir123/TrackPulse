import logging
from time import sleep

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import OperationalError, close_old_connections

from dispatch.offer_expiry import process_expired_offers


logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Expire overdue delivery offers and recover expired rider reservations."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Process one expiry batch and exit.")

    def handle(self, *args, **options):
        if options["once"]:
            self.stdout.write(f"Expired or recovered {process_expired_offers()} offer reservations.")
            return

        self.stdout.write("Offer expiry worker started.")
        try:
            while True:
                close_old_connections()
                try:
                    processed = process_expired_offers()
                except OperationalError:
                    logger.warning("Offer expiry database connection interrupted. Retrying.")
                    processed = 0
                if not processed:
                    sleep(settings.TRACKPULSE_DISPATCH_POLL_SECONDS)
        except KeyboardInterrupt:
            self.stdout.write("Offer expiry worker stopped.")
        finally:
            close_old_connections()
