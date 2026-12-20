from dataclasses import dataclass
from datetime import timedelta
from math import isfinite

from django.conf import settings
from django.utils import timezone

from .geo_distance import GeoDistanceService
from .location_store import latest_positions
from .positions import RiderPosition


class ArrivalLocationError(Exception):
    def __init__(self, code, message, *, fields=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.fields = fields


@dataclass(frozen=True)
class ArrivalLocation:
    latitude: float
    longitude: float
    metadata: dict


def validate_arrival(rider, delivery, *, target, now, reading=None):
    """Check that the rider is at the target, while the caller holds the rider lock.

    The app sends its GPS reading along with the action. The decision then needs neither Kafka nor
    Redis, and it cannot see an older position because the tracking consumer is still behind.
    Without a reading, the rider's newest known position counts.
    """
    if target not in ("pickup", "dropoff"):
        raise ValueError("Arrival target must be pickup or dropoff.")

    if reading is not None:
        reading = RiderPosition(rider_id=rider.pk, received_at=now, **reading)
    else:
        reading = latest_positions([rider.pk]).get(rider.pk)
    if reading is None:
        raise ArrivalLocationError("gps_location_missing", "Submit your current GPS location first.")

    _validate_timestamps(reading, now)
    accuracy = reading.accuracy_meters
    if accuracy is not None and (not isfinite(accuracy) or accuracy <= 0):
        raise ArrivalLocationError("gps_location_invalid", "The latest GPS reading has invalid accuracy.")

    max_accuracy = settings.TRACKPULSE_GEOFENCE_MAX_ACCURACY_METERS
    if accuracy is None or accuracy > max_accuracy:
        raise ArrivalLocationError(
            "gps_accuracy_insufficient",
            f"Submit a GPS reading with a reported accuracy of {max_accuracy:g} metres or better.",
        )

    position = _coordinates(reading.latitude, reading.longitude)
    order = delivery.order
    if target == "pickup":
        destination = _coordinates(order.pickup_latitude, order.pickup_longitude)
        label = "pickup"
    else:
        destination = _coordinates(order.dropoff_latitude, order.dropoff_longitude)
        label = "drop-off"

    distance = GeoDistanceService.distance_km(position, destination) * 1000
    radius = settings.TRACKPULSE_GEOFENCE_RADIUS_METERS
    if distance > radius:
        raise ArrivalLocationError(
            f"outside_{target}_geofence", f"You are too far from the {label} location.",
            fields={"distance_meters": [f"{distance:.2f}"], "allowed_radius_meters": [f"{radius:g}"]},
        )

    latitude, longitude = position
    return ArrivalLocation(
        latitude=latitude,
        longitude=longitude,
        metadata={
            "distance_meters": distance,
            "accuracy_meters": accuracy,
            "recorded_at": reading.recorded_at.isoformat(),
            "received_at": reading.received_at.isoformat(),
        },
    )


def _validate_timestamps(reading, now):
    recorded_at, received_at = reading.recorded_at, reading.received_at
    if (
        recorded_at is None
        or received_at is None
        or timezone.is_naive(recorded_at)
        or timezone.is_naive(received_at)
        or recorded_at > received_at
        or received_at > now
    ):
        raise ArrivalLocationError(
            "gps_location_invalid", "The GPS timestamps are invalid. Submit a new location reading.",
        )

    cutoff = now - timedelta(seconds=settings.TRACKPULSE_GEOFENCE_MAX_AGE_SECONDS)
    if recorded_at < cutoff or received_at < cutoff:
        raise ArrivalLocationError("gps_location_stale", "The latest GPS reading is too old. Submit a new location.")


def _coordinates(latitude, longitude):
    try:
        latitude, longitude = float(latitude), float(longitude)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ArrivalLocationError("gps_location_invalid", "The latest GPS coordinates are invalid.") from exc
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ArrivalLocationError("gps_location_invalid", "The latest GPS coordinates are invalid.")
    return latitude, longitude
