from dataclasses import dataclass
from datetime import timedelta
from heapq import nsmallest

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from accounts.models import RiderProfile, User
from tracking.geo_distance import GeoDistanceService
from tracking.models import LatestRiderLocation
from tracking.routing import OutsideServiceArea, RouteNotFound, RoutingService


@dataclass(frozen=True)
class NearbyRider:
    rider_id: int
    username: str
    location: tuple[float, float]
    geographic_distance_km: float


def eligible_locations(now, *, availability=RiderProfile.AvailabilityStatus.AVAILABLE):
    freshness = timedelta(seconds=settings.TRACKPULSE_GPS_FRESHNESS_SECONDS)
    return LatestRiderLocation.objects.filter(
        rider__user__is_active=True,
        rider__user__role=User.Role.RIDER,
        rider__is_online=True,
        rider__availability_status=availability,
        recorded_at__range=(now - freshness, now),
    )


class RiderSearchService:
    def shortlist(self, pickup, *, now=None, excluded_rider_ids=()):
        now = timezone.now() if now is None else now
        max_radius_km = max(settings.TRACKPULSE_SEARCH_RADII_KM)
        bounds = GeoDistanceService.bounding_box(pickup, max_radius_km)
        locations = eligible_locations(now).filter(
            latitude__range=(bounds.min_latitude, bounds.max_latitude),
        ).exclude(rider_id__in=excluded_rider_ids)
        if bounds.longitude_ranges:
            longitude_filter = Q()
            for allowed_range in bounds.longitude_ranges:
                longitude_filter |= Q(longitude__range=allowed_range)
            locations = locations.filter(longitude_filter)

        candidates = self._nearby(locations, pickup, max_radius_km)
        return nsmallest(
            settings.TRACKPULSE_MAX_SHORTLISTED_RIDERS,
            candidates,
            key=lambda rider: (rider.geographic_distance_km, rider.rider_id),
        )

    @staticmethod
    def _nearby(locations, pickup, max_radius_km):
        rows = locations.values_list(
            "rider_id", "rider__user__username", "latitude", "longitude"
        ).iterator()
        for rider_id, username, latitude, longitude in rows:
            point = (float(latitude), float(longitude))
            distance_km = GeoDistanceService.distance_km(pickup, point)
            if distance_km <= max_radius_km:
                yield NearbyRider(rider_id, username, point, distance_km)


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
