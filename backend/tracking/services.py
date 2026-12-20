from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from accounts.models import RiderProfile
from events.factory import build_rider_location_updated_event
from events.services import save_to_outbox

from .models import LatestRiderLocation, RiderLocation


MAX_LOCATION_AGE = timedelta(minutes=5)
MAX_CLOCK_SKEW = timedelta(seconds=30)


class StaleLocation(Exception):
    pass


class FutureLocation(Exception):
    pass


def get_rider_profile(user):
    rider, _ = RiderProfile.objects.get_or_create(user=user)
    return rider


def _lock_rider_profile(user):
    rider = get_rider_profile(user)
    return RiderProfile.objects.select_for_update().get(pk=rider.pk)


@transaction.atomic
def update_vehicle_type(user, vehicle_type):
    rider = _lock_rider_profile(user)
    rider.vehicle_type = vehicle_type
    rider.last_seen_at = timezone.now()
    rider.save(update_fields=("vehicle_type", "last_seen_at", "updated_at"))
    return rider


@transaction.atomic
def set_rider_online(user, *, is_online):
    rider = _lock_rider_profile(user)
    rider.is_online = is_online
    rider.last_seen_at = timezone.now()
    rider.save(update_fields=("is_online", "last_seen_at", "updated_at"))
    return rider


@transaction.atomic
def record_rider_location(user, *, latitude, longitude, recorded_at, accuracy_meters=None):
    received_at = timezone.now()
    rider = _lock_rider_profile(user)
    now = timezone.now()
    if recorded_at > now + MAX_CLOCK_SKEW:
        raise FutureLocation("Location timestamp is more than 30 seconds ahead of server time.")
    if recorded_at < now - MAX_LOCATION_AGE:
        raise StaleLocation("Location timestamp is more than five minutes old.")

    latest = getattr(rider, "latest_location", None)
    if latest is not None and recorded_at <= latest.recorded_at:
        raise StaleLocation("Location timestamp must be newer than the last accepted reading.")

    position = {
        "latitude": latitude,
        "longitude": longitude,
        "recorded_at": recorded_at,
        "received_at": received_at,
        "accuracy_meters": accuracy_meters,
    }
    location = RiderLocation.objects.create(rider=rider, **position)
    LatestRiderLocation.objects.update_or_create(rider=rider, defaults=position)
    rider.last_seen_at = now
    rider.save(update_fields=("last_seen_at", "updated_at"))
    save_to_outbox(build_rider_location_updated_event(location))
    return location
