from accounts.models import RiderProfile, User


def riders_with_latest_location():
    return RiderProfile.objects.filter(
        user__role=User.Role.RIDER,
        user__is_active=True,
    ).select_related("latest_location").order_by("pk")


def serialize_location(location):
    return {
        "latitude": format(location.latitude, ".6f"),
        "longitude": format(location.longitude, ".6f"),
        "recorded_at": location.recorded_at.isoformat(),
    }


def serialize_rider(rider):
    latest = getattr(rider, "latest_location", None)
    return {
        "id": rider.pk,
        "user_id": rider.user_id,
        "vehicle_type": rider.vehicle_type,
        "is_online": rider.is_online,
        "availability_status": rider.availability_status,
        "last_seen_at": rider.last_seen_at,
        "created_at": rider.created_at,
        "updated_at": rider.updated_at,
        "latest_location": serialize_location(latest) if latest is not None else None,
    }
