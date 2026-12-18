from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, TestCase, override_settings

from accounts.models import RiderProfile, User
from dispatch.rider_search import NearbyRider, RiderRankingService, RiderSearchService
from tracking.geo_distance import GeoDistanceService
from tracking.models import LatestRiderLocation
from tracking.routing import GraphUnavailable, OutsideServiceArea, RouteNotFound


PICKUP = (32.1877, 74.1945)
NOW = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)


class GeoDistanceTests(SimpleTestCase):
    def test_distance_uses_latitude_and_longitude_in_kilometers(self):
        self.assertEqual(GeoDistanceService.distance_km(PICKUP, PICKUP), 0)
        self.assertAlmostEqual(
            GeoDistanceService.distance_km(PICKUP, (32.1977, 74.1945)), 1.112, places=3
        )

    def test_bounding_box_wraps_the_antimeridian(self):
        bounds = GeoDistanceService.bounding_box((0, 179.98), 10)
        self.assertEqual(len(bounds.longitude_ranges), 2)
        self.assertTrue(any(low <= -179.98 <= high for low, high in bounds.longitude_ranges))
        self.assertTrue(any(low <= 179.98 <= high for low, high in bounds.longitude_ranges))

    def test_bounding_box_reaching_a_pole_accepts_all_longitudes(self):
        bounds = GeoDistanceService.bounding_box((89.99, 12), 10)
        self.assertEqual(bounds.max_latitude, 90.0)
        self.assertEqual(bounds.longitude_ranges, ())


@override_settings(
    TRACKPULSE_SEARCH_RADII_KM=(3, 6, 10),
    TRACKPULSE_GPS_FRESHNESS_SECONDS=15,
    TRACKPULSE_MAX_SHORTLISTED_RIDERS=10,
)
class RiderSearchTests(TestCase):
    def add_rider(
        self, name, *, latitude=PICKUP[0], longitude=PICKUP[1],
        recorded_at=NOW, is_active=True, role=User.Role.RIDER,
        is_online=True, availability=RiderProfile.AvailabilityStatus.AVAILABLE,
    ):
        user = User.objects.create_user(username=name, role=role, is_active=is_active)
        rider = RiderProfile.objects.create(
            user=user, is_online=is_online, availability_status=availability
        )
        if recorded_at is not None:
            LatestRiderLocation.objects.create(
                rider=rider,
                latitude=Decimal(str(latitude)),
                longitude=Decimal(str(longitude)),
                recorded_at=recorded_at,
            )
        return rider

    def test_filters_current_role_availability_and_gps_freshness(self):
        eligible = self.add_rider("fresh", recorded_at=NOW - timedelta(seconds=15))
        self.add_rider("off", is_online=False)
        self.add_rider("inactive", is_active=False)
        self.add_rider("formerly-rider", role=User.Role.CUSTOMER)
        self.add_rider("busy", availability=RiderProfile.AvailabilityStatus.BUSY)
        self.add_rider("reserved", availability=RiderProfile.AvailabilityStatus.RESERVED)
        self.add_rider("stale", recorded_at=NOW - timedelta(seconds=15, microseconds=1))
        self.add_rider("future", recorded_at=NOW + timedelta(microseconds=1))
        self.add_rider("no-gps", recorded_at=None)

        with self.assertNumQueries(1):
            shortlist = RiderSearchService().shortlist(PICKUP, now=NOW)
        self.assertEqual([rider.rider_id for rider in shortlist], [eligible.pk])
        self.assertEqual(shortlist[0].username, "fresh")

    def test_bounding_box_prefilters_far_points_and_radius_excludes_corner(self):
        nearest = self.add_rider("near")
        self.add_rider("outside-box", latitude=32.4)
        self.add_rider("inside-box-outside-radius", latitude=32.2677, longitude=74.2845)
        with patch.object(
            GeoDistanceService, "distance_km", wraps=GeoDistanceService.distance_km
        ) as distance:
            shortlist = RiderSearchService().shortlist(PICKUP, now=NOW)

        self.assertEqual(distance.call_count, 2)
        self.assertEqual([rider.rider_id for rider in shortlist], [nearest.pk])

    @override_settings(TRACKPULSE_MAX_SHORTLISTED_RIDERS=2)
    def test_shortlist_limits_and_orders_by_distance_then_rider_id(self):
        self.add_rider("far", latitude=32.1977)
        first = self.add_rider("first")
        second = self.add_rider("second")
        self.add_rider("third")

        shortlist = RiderSearchService().shortlist(PICKUP, now=NOW)
        self.assertEqual([rider.rider_id for rider in shortlist], [first.pk, second.pk])

    def test_antimeridian_range_is_applied_to_actual_location_query(self):
        eligible = self.add_rider("across", latitude=0, longitude=-179.98)
        self.add_rider("far", latitude=0, longitude=-179.8)

        shortlist = RiderSearchService().shortlist((0, 179.98), now=NOW)
        self.assertEqual([rider.rider_id for rider in shortlist], [eligible.pk])


@override_settings(
    TRACKPULSE_SEARCH_RADII_KM=(3, 6, 10),
    TRACKPULSE_RIDER_RANKING_ORDER=("duration_seconds", "distance_m", "rider_id"),
)
class RiderRankingTests(SimpleTestCase):
    @staticmethod
    def candidate(rider_id, distance):
        return NearbyRider(rider_id, f"rider-{rider_id}", (32.18, 74.19 + rider_id / 10000), distance)

    @staticmethod
    def route(duration_seconds, distance_m):
        result = Mock(duration_seconds=duration_seconds, distance_m=distance_m)
        result.as_dict.return_value = {
            "distance_km": round(distance_m / 1000, 3),
            "estimated_duration_seconds": round(duration_seconds),
            "estimated_duration_minutes": round(duration_seconds / 60, 2),
            "route_geometry": None,
        }
        return result

    @patch.object(RiderSearchService, "shortlist")
    def test_ranks_by_unrounded_eta_then_distance_then_rider_id(self, shortlist):
        shortlist.return_value = [self.candidate(i, distance) for i, distance in (
            (7, 0.5), (3, 1.0), (1, 1.2), (8, 2.0), (9, 3.2),
        )]
        router = Mock()
        router.route.side_effect = [
            self.route(90.0, 1500),
            self.route(90.0, 1500),
            self.route(90.0, 1700),
            self.route(89.9, 1900),
        ]

        result = RiderRankingService(router).rank_for_pickup(PICKUP, now=NOW)

        self.assertEqual(result["search_radius_km"], 3)
        self.assertEqual([item["rider_id"] for item in result["candidates"]], [8, 3, 7, 1])
        self.assertEqual(set(result["candidates"][0]), {
            "rider_id", "username", "geographic_distance_km", "distance_km",
            "estimated_duration_seconds", "estimated_duration_minutes",
        })
        router.validate_location.assert_called_once_with(PICKUP)
        router.route.assert_any_call(shortlist.return_value[0].location, PICKUP, include_geometry=False)
        self.assertEqual(router.route.call_count, 4)
        shortlist.assert_called_once_with(PICKUP, now=NOW, excluded_rider_ids=())

    @override_settings(TRACKPULSE_RIDER_RANKING_ORDER=("distance_m", "duration_seconds", "rider_id"))
    @patch.object(RiderSearchService, "shortlist")
    def test_ranking_uses_the_configured_order(self, shortlist):
        shortlist.return_value = [self.candidate(1, 1.0), self.candidate(2, 2.0)]
        router = Mock()
        router.route.side_effect = [self.route(80, 1500), self.route(90, 1200)]

        result = RiderRankingService(router).rank_for_pickup(PICKUP)

        self.assertEqual([item["rider_id"] for item in result["candidates"]], [2, 1])

    @patch.object(RiderSearchService, "shortlist")
    def test_expands_past_disconnected_and_out_of_area_riders(self, shortlist):
        shortlist.return_value = [
            self.candidate(1, 1.0), self.candidate(2, 2.0), self.candidate(3, 4.0)
        ]
        router = Mock()
        router.route.side_effect = [
            RouteNotFound("No route"), OutsideServiceArea("Outside"), self.route(120, 2300)
        ]

        result = RiderRankingService(router).rank_for_pickup(PICKUP, include_search_history=True)

        self.assertEqual(result["search_radius_km"], 6)
        self.assertEqual([item["rider_id"] for item in result["candidates"]], [3])
        self.assertEqual(result["search_history"], [
            {"radius": 3, "candidates_found": 0}, {"radius": 6, "candidates_found": 1},
        ])
        self.assertEqual(router.route.call_count, 3)

    @patch.object(RiderSearchService, "shortlist", return_value=[])
    def test_returns_empty_results_when_no_rider_can_be_considered(self, _shortlist):
        router = Mock()
        result = RiderRankingService(router).rank_for_pickup(PICKUP)

        self.assertEqual(result, {"search_radius_km": None, "candidates": []})
        router.validate_location.assert_called_once_with(PICKUP)
        router.route.assert_not_called()

    @patch.object(RiderSearchService, "shortlist")
    def test_returns_empty_results_when_none_of_the_shortlist_has_a_route(self, shortlist):
        shortlist.return_value = [self.candidate(1, 1.0)]
        router = Mock()
        router.route.side_effect = RouteNotFound("No route")

        self.assertEqual(
            RiderRankingService(router).rank_for_pickup(PICKUP),
            {"search_radius_km": None, "candidates": []},
        )

    @patch.object(RiderSearchService, "shortlist")
    def test_does_not_hide_missing_graph_or_outside_pickup(self, shortlist):
        for error in (GraphUnavailable("Missing"), OutsideServiceArea("Outside")):
            with self.subTest(error=type(error)):
                router = Mock()
                router.validate_location.side_effect = error
                with self.assertRaises(type(error)):
                    RiderRankingService(router).rank_for_pickup(PICKUP)
                router.route.assert_not_called()
        shortlist.assert_not_called()
