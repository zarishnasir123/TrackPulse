from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import RiderProfile
from events.factory import build_rider_location_updated_event
from events.telemetry import publish_telemetry
from orders.lifecycle import DeliveryStatus

from .models import DeliveryTracking, LatestRiderLocation, RiderLocation
from .positions import RiderPosition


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


def report_rider_location(user, *, latitude, longitude, recorded_at, accuracy_meters=None):
    """Hand a GPS reading to Kafka and return it once Kafka has confirmed it.

    The reading is not written to the database here. The tracking consumer stores it, and it also
    recognises readings that arrive twice or too late. Raise PublishError if Kafka does not confirm.
    """
    now = timezone.now()
    if recorded_at > now + MAX_CLOCK_SKEW:
        raise FutureLocation("Location timestamp is more than 30 seconds ahead of server time.")
    if recorded_at < now - MAX_LOCATION_AGE:
        raise StaleLocation("Location timestamp is more than five minutes old.")

    position = RiderPosition(
        rider_id=get_rider_profile(user).pk, latitude=float(latitude), longitude=float(longitude),
        recorded_at=recorded_at, received_at=now,
        accuracy_meters=None if accuracy_meters is None else float(accuracy_meters),
    )
    publish_telemetry(build_rider_location_updated_event(position))
    return position


@transaction.atomic
def persist_position(position):
    """Store one sample of a rider's route in PostgreSQL. Storing the same reading twice changes nothing."""
    if not RiderProfile.objects.filter(pk=position.rider_id).exists():
        # The account was deleted while its last readings were still waiting in Kafka.
        return
    values = {
        "latitude": position.latitude, "longitude": position.longitude,
        "recorded_at": position.recorded_at, "received_at": position.received_at,
        "accuracy_meters": position.accuracy_meters,
    }
    RiderLocation.objects.bulk_create(
        [RiderLocation(rider_id=position.rider_id, **values)], ignore_conflicts=True,
    )
    _, created = LatestRiderLocation.objects.get_or_create(rider_id=position.rider_id, defaults=values)
    if not created:
        LatestRiderLocation.objects.filter(
            rider_id=position.rider_id, recorded_at__lt=position.recorded_at,
        ).update(**values)
    RiderProfile.objects.filter(
        Q(last_seen_at__isnull=True) | Q(last_seen_at__lt=position.received_at), pk=position.rider_id,
    ).update(last_seen_at=position.received_at)
    # Customers may see the position while the rider is working on their order.
    DeliveryTracking.objects.filter(
        Q(location_recorded_at__isnull=True) | Q(location_recorded_at__lt=position.recorded_at),
        rider_id=position.rider_id, status__in=(DeliveryStatus.ASSIGNED, DeliveryStatus.PICKED_UP),
    ).update(
        latitude=position.latitude, longitude=position.longitude, location_recorded_at=position.recorded_at,
    )
