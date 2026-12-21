from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import networkx as nx
import osmnx as ox
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, override_settings
from shapely.geometry import LineString, box

from tracking.road_graph import _read_cached_graph, load_road_graph, service_area_box
from tracking.routing import GraphUnavailable, OutsideServiceArea, RouteNotFound, RoutingService


ORIGIN = (32.1800, 74.1800)
DESTINATION = (32.1800, 74.1820)
DETOUR = (32.1810, 74.1810)
SERVICE_AREA = box(74.1700, 32.1700, 74.2000, 32.2000)


def road_graph():
    graph = nx.MultiDiGraph(crs="EPSG:4326", service_area_wkt=SERVICE_AREA.wkt)
    for node, (latitude, longitude) in enumerate((ORIGIN, DESTINATION, DETOUR), start=1):
        graph.add_node(node, x=longitude, y=latitude)
    graph.add_edge(1, 2, length=200, travel_time=80, highway="residential")
    graph.add_edge(
        1, 3, length=140, travel_time=10, highway="primary",
        geometry=LineString([(74.1810, 32.1810), (74.1806, 32.1814), (74.1800, 32.1800)]),
    )
    graph.add_edge(1, 3, length=160, travel_time=10, highway="primary")
    graph.add_edge(3, 2, length=150, travel_time=15, highway="primary")
    return graph


@override_settings(TRACKPULSE_MAX_SNAP_DISTANCE_METERS=500)
class RoutingServiceTests(SimpleTestCase):
    def test_route_minimizes_time_and_uses_shorter_parallel_edge_when_times_tie(self):
        result = RoutingService(graph=road_graph()).route(ORIGIN, DESTINATION)

        self.assertEqual(result.distance_m, 290)
        self.assertEqual(result.duration_seconds, 25)
        self.assertEqual(result.as_dict(), {
            "distance_km": 0.29,
            "estimated_duration_seconds": 25,
            "estimated_duration_minutes": 0.42,
            "route_geometry": {
                "type": "LineString",
                "coordinates": [
                    [74.18, 32.18],
                    [74.1806, 32.1814],
                    [74.181, 32.181],
                    [74.182, 32.18],
                ],
            },
        })

    def test_route_preserves_one_way_edges(self):
        with self.assertRaises(RouteNotFound):
            RoutingService(graph=road_graph()).route(DESTINATION, ORIGIN)

    def test_same_node_returns_zero_and_valid_linestring(self):
        result = RoutingService(graph=road_graph()).route(ORIGIN, ORIGIN)

        self.assertEqual(result.distance_m, 0)
        self.assertEqual(result.duration_seconds, 0)
        coordinates = result.as_dict()["route_geometry"]["coordinates"]
        self.assertEqual(coordinates, [[74.18, 32.18], [74.18, 32.18]])

    def test_ranking_can_skip_geometry(self):
        result = RoutingService(graph=road_graph()).route(
            ORIGIN, DESTINATION, include_geometry=False
        )

        self.assertIsNone(result.coordinates)
        self.assertEqual(result.duration_seconds, 25)

    def test_route_rejects_coordinates_outside_service_polygon(self):
        with self.assertRaises(OutsideServiceArea):
            RoutingService(graph=road_graph()).route((32.3000, 74.1800), DESTINATION)

    def test_route_rejects_location_too_far_from_the_driving_network(self):
        with self.assertRaises(RouteNotFound):
            RoutingService(graph=road_graph()).route((32.1950, 74.1950), DESTINATION)

    def test_rejects_invalid_edge_costs(self):
        graph = road_graph()
        graph[1][2][0]["travel_time"] = -1

        with self.assertRaises(GraphUnavailable):
            RoutingService(graph=graph)


@override_settings(TRACKPULSE_MAX_SNAP_DISTANCE_METERS=500)
class RoadGraphTests(SimpleTestCase):
    def setUp(self):
        self.addCleanup(_read_cached_graph.cache_clear)
        _read_cached_graph.cache_clear()

    def test_runtime_graph_is_cached_and_reloaded_when_replaced(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "roads.graphml"
            graph = road_graph()
            ox.io.save_graphml(graph, filepath=path)

            with patch.object(ox.io, "load_graphml", wraps=ox.io.load_graphml) as read:
                original = load_road_graph(path)
                self.assertIs(load_road_graph(path), original)

                graph[1][2][0]["travel_time"] = 5
                replacement = path.with_name("new-graph.graphml")
                ox.io.save_graphml(graph, filepath=replacement)
                replacement.replace(path)

                with self.settings(TRACKPULSE_ROAD_GRAPH_PATH=path):
                    result = RoutingService().route(ORIGIN, DESTINATION)
                self.assertEqual(result.duration_seconds, 5)
                self.assertEqual(read.call_count, 2)

    def test_missing_graph_is_controlled_without_network_calls(self):
        with TemporaryDirectory() as directory, self.settings(
            TRACKPULSE_ROAD_GRAPH_PATH=Path(directory) / "missing.graphml"
        ), patch.object(ox.graph, "graph_from_polygon") as download:
            with self.assertRaises(GraphUnavailable):
                RoutingService()
            download.assert_not_called()

    def test_corrupt_graph_is_a_controlled_error(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.graphml"
            path.write_text("Not GraphML", encoding="utf-8")

            with self.assertRaises(GraphUnavailable):
                load_road_graph(path)

    def test_prepare_command_saves_directed_graph_with_boundary_and_times(self):
        region = Mock()
        region.to_crs.return_value.geometry.union_all.return_value = SERVICE_AREA
        previous_http_settings = (ox.settings.requests_timeout, ox.settings.overpass_url)

        def mock_download(boundary, **kwargs):
            self.assertEqual(ox.settings.requests_timeout, 40)
            self.assertEqual(ox.settings.overpass_url, "https://routing.example.test/api")
            self.assertIn("TrackPulse/0.8", ox.settings.http_user_agent)
            self.assertEqual(Path(ox.settings.cache_folder), Path(directory) / "osm-cache")
            return road_graph()

        with TemporaryDirectory() as directory, self.settings(
            TRACKPULSE_ROAD_GRAPH_PATH=Path(directory) / "roads.graphml",
            TRACKPULSE_SERVICE_AREA="Gujranwala, Punjab, Pakistan",
            TRACKPULSE_ROAD_NETWORK_TYPE="drive",
            TRACKPULSE_OSM_REQUEST_TIMEOUT_SECONDS=40,
            TRACKPULSE_OSM_OVERPASS_URL="https://routing.example.test/api",
        ), patch.object(ox.geocoder, "geocode_to_gdf", return_value=region) as geocode, patch.object(
            ox.graph, "graph_from_polygon", side_effect=mock_download
        ) as download:
            call_command("prepare_road_graph")

            self.assertEqual(
                (ox.settings.requests_timeout, ox.settings.overpass_url), previous_http_settings
            )
            geocode.assert_called_once_with("Gujranwala, Punjab, Pakistan")
            download.assert_called_once_with(SERVICE_AREA, network_type="drive", retain_all=True)
            cached = load_road_graph()
            self.assertTrue(cached.graph.is_directed())
            self.assertEqual(cached.boundary, SERVICE_AREA)
            self.assertTrue(all(edge["travel_time"] > 0 for _, _, edge in cached.graph.edges(data=True)))

    def test_prepare_command_takes_a_box_without_asking_for_a_place(self):
        with TemporaryDirectory() as directory, self.settings(
            TRACKPULSE_ROAD_GRAPH_PATH=Path(directory) / "roads.graphml",
            TRACKPULSE_SERVICE_AREA=" 74.17, 32.17, 74.20, 32.20 ",
            TRACKPULSE_ROAD_NETWORK_TYPE="drive",
        ), patch.object(ox.geocoder, "geocode_to_gdf") as geocode, patch.object(
            ox.graph, "graph_from_polygon", return_value=road_graph()
        ) as download:
            call_command("prepare_road_graph")

            geocode.assert_not_called()
            download.assert_called_once_with(SERVICE_AREA, network_type="drive", retain_all=True)
            self.assertEqual(load_road_graph().boundary, SERVICE_AREA)

    def test_place_names_with_four_parts_are_still_names(self):
        self.assertIsNone(service_area_box("Model Town, Gujranwala, Punjab, Pakistan"))
        self.assertIsNone(service_area_box("Gujranwala, Punjab, Pakistan"))

    def test_a_broken_or_huge_box_is_refused_before_any_download(self):
        for area in ("74.20,32.17,74.17,32.20", "74.17,32.17,74.20,95", "74.17,nan,74.20,32.20", "70,30,76,34"):
            with self.subTest(area=area), TemporaryDirectory() as directory, self.settings(
                TRACKPULSE_ROAD_GRAPH_PATH=Path(directory) / "roads.graphml", TRACKPULSE_SERVICE_AREA=area,
            ), patch.object(ox.geocoder, "geocode_to_gdf") as geocode, patch.object(
                ox.graph, "graph_from_polygon"
            ) as download:
                with self.assertRaisesMessage(CommandError, "TRACKPULSE_SERVICE_AREA"):
                    call_command("prepare_road_graph")
                geocode.assert_not_called()
                download.assert_not_called()
                self.assertFalse((Path(directory) / "roads.graphml").exists())
