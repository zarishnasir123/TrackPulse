from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from core.demo_history import PREFIX, DemoHistory


class Command(BaseCommand):
    help = "Add several weeks of believable delivery history for demos. Development only. Runs once."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=28, help="How many days to fill, until today (default: 28).")
        parser.add_argument("--orders-per-day", type=int, default=14, help="Average number of orders (default: 14).")
        parser.add_argument("--seed", type=int, default=7, help="The same number always invents the same history.")
        parser.add_argument(
            "--password", help="Let the demo accounts sign in with this password. It also works later, for an existing history.",
        )

    def handle(self, *args, days, orders_per_day, seed, password=None, **options):
        if not settings.DEBUG:
            raise CommandError("Demo data is for development only. Set DJANGO_DEBUG=True.")
        if days < 1 or orders_per_day < 1:
            raise CommandError("Days and orders per day must be positive.")
        if password is not None:
            try:
                validate_password(password)
            except ValidationError as exc:
                raise CommandError(" ".join(exc.messages)) from exc

        if not self._accounts().exists():
            self._write_history(days, orders_per_day, seed)
        elif password is None:
            raise CommandError(f"There are {PREFIX}* accounts already, so nothing was added.")
        if password is not None:
            count = self._accounts().update(password=make_password(password))
            self.stdout.write(self.style.SUCCESS(f"{count} demo accounts can sign in now, for example {PREFIX}dispatcher@example.com."))

    def _accounts(self):
        # The address too, because a real customer may choose a name that starts like this.
        return User.objects.filter(username__startswith=PREFIX, email__startswith=PREFIX, email__endswith="@example.com")

    def _write_history(self, days, orders_per_day, seed):
        self.stdout.write("Inventing the history. This takes up to a minute.")
        with transaction.atomic():
            written = DemoHistory(days=days, orders_per_day=orders_per_day, seed=seed).write()
        for name, count in written.items():
            self.stdout.write(f"  {count:6d} {name}")
        self.stdout.write(f"All accounts of this history start with {PREFIX}. They can sign in once you set a --password.")
