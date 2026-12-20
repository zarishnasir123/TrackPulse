from dataclasses import dataclass
from datetime import timedelta
from heapq import nsmallest

from django.conf import settings
from django.utils import timezone

from accounts.models import RiderProfile, User
from tracking.geo_distance import GeoDistanceService
from tracking.location_store import latest_positions
from tracking.routing import OutsideServiceArea, RouteNotFound, RoutingService


@dataclass(frozen=True)
class NearbyRider:
    rider_id: int
    username: str
    location: tuple[float, float]
    geographic_distance_km: float


def eligible_positions(now, *, availability=RiderProfile.AvailabilityStatus.AVAILABLE, rider_ids=None):
    """Return the positions of the riders who can take a delivery right now, by rider ID.

    PostgreSQL decides who is eligible, and the location store only knows where they are.
    A rider without a fresh position is left out until the next GPS reading arrives.
    """
    riders = RiderProfile.objects.filter(
        user__is_active=True, user__role=User.Role.RIDER, is_online=True, availability_status=availability,
    )
    if rider_ids is not None:
        riders = riders.filter(pk__in=rider_ids)
    oldest = now - timedelta(seconds=settings.TRACKPULSE_GPS_FRESHNESS_SECONDS)
    return {
        rider_id: position
        for rider_id, position in latest_positions(riders.values_list("pk", flat=True)).items()
        if oldest <= position.recorded_at <= now
    }


class RiderSearchService:
    def shortlist(self, pickup, *, now=None, excluded_rider_ids=()):
        """Return the nearest eligible riders within the largest search radius."""
        positions = eligible_positions(timezone.now() if now is None else now)
        max_radius_km = max(settings.TRACKPULSE_SEARCH_RADII_KM)
        nearby = []
        for rider_id in positions.keys() - set(excluded_rider_ids):
            distance_km = GeoDistanceService.distance_km(pickup, positions[rider_id].point)
            if distance_km <= max_radius_km:
                nearby.append((distance_km, rider_id))
        nearest = nsmallest(settings.TRACKPULSE_MAX_SHORTLISTED_RIDERS, nearby)

        usernames = dict(
            RiderProfile.objects.filter(pk__in=[rider_id for _, rider_id in nearest])
            .values_list("pk", "user__username")
        )
        return [
            NearbyRider(rider_id, usernames[rider_id], positions[rider_id].point, distance_km)
            for distance_km, rider_id in nearest if rider_id in usernames
        ]


class RiderRankingService:
    def __init__(self, router=None):
        self.router = router

    def rank_for_pickup(self, pickup, *, now=None, include_search_history=False, excluded_rider_ids=()):
        router = RoutingService() if self.router is None else self.router
        router.validate_location(pickup)
        shortlist = RiderSearchService().shortlist(pickup, now=now, excluded_rider_ids=excluded_rider_ids)
        radii = sorted(settings.TRACKPULSE_SEARCH_RADII_KM)
        selected_radius = None
        ranked = []

        # The shortlist is ordered by straight-line distance, so once a ring
        # has a routable rider we can stop after checking that ring.
        for rider in shortlist:
            if selected_radius is not None and rider.geographic_distance_km > selected_radius:
                break
            try:
                route = router.route(rider.location, pickup, include_geometry=False)
            except (OutsideServiceArea, RouteNotFound):
                continue
            if selected_radius is None:
                selected_radius = next(
                    radius for radius in radii if rider.geographic_distance_km <= radius
                )
            ranked.append((rider, route))

        ranked.sort(key=self._ranking_key)
        result = {
            "search_radius_km": selected_radius,
            "candidates": [self._serialize_candidate(rider, route) for rider, route in ranked],
        }
        if include_search_history:
            # Earlier rings had no routable riders. Later rings were not searched.
            last_radius = radii[-1] if selected_radius is None else selected_radius
            result["search_history"] = [
                {"radius": radius, "candidates_found": len(ranked) if radius == selected_radius else 0}
                for radius in radii
                if radius <= last_radius
            ]
        return result

    @staticmethod
    def _ranking_key(pair):
        rider, route = pair
        values = {
            "duration_seconds": route.duration_seconds,
            "distance_m": route.distance_m,
            "rider_id": rider.rider_id,
        }
        return tuple(values[field] for field in settings.TRACKPULSE_RIDER_RANKING_ORDER)

    @staticmethod
    def _serialize_candidate(rider, route):
        route_data = route.as_dict()
        return {
            "rider_id": rider.rider_id,
            "username": rider.username,
            "geographic_distance_km": round(rider.geographic_distance_km, 3),
            "distance_km": route_data["distance_km"],
            "estimated_duration_seconds": route_data["estimated_duration_seconds"],
            "estimated_duration_minutes": route_data["estimated_duration_minutes"],
        }
