from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.utils import timezone

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class RiderPosition:
    """One GPS reading of a rider, no matter whether it came from a request, Redis or PostgreSQL."""

    rider_id: int
    latitude: float
    longitude: float
    recorded_at: datetime
    received_at: datetime | None = None
    accuracy_meters: float | None = None

    @property
    def point(self):
        return self.latitude, self.longitude

    @property
    def is_stale(self):
        """Whether the signal is lost, because nothing newer has arrived for a while."""
        return timezone.now() - self.recorded_at > timedelta(seconds=settings.TRACKPULSE_LOCATION_CACHE_SECONDS)

    @property
    def sequence(self):
        """A number that only grows for a rider. It is the GPS time, so a restart cannot reset it."""
        return (self.recorded_at - _EPOCH) // timedelta(microseconds=1)
