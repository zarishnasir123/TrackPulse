"""Fastest directed driving routes over a prepared TrackPulse road graph."""

from dataclasses import dataclass
from math import ceil

import networkx as nx
from django.conf import settings
from shapely.geometry import LineString, Point

from .road_graph import GraphUnavailable, RoadGraph, load_road_graph


__all__ = ["GraphUnavailable", "OutsideServiceArea", "RouteNotFound", "RoutingService"]


class OutsideServiceArea(Exception):
    pass


class RouteNotFound(Exception):
    pass


@dataclass(frozen=True)
class RouteResult:
    distance_m: float
    duration_seconds: float
    coordinates: tuple[tuple[float, float], ...] | None = None

    def as_dict(self):
        seconds = ceil(self.duration_seconds)
        return {
            "distance_km": round(self.distance_m / 1000, 3),
            "estimated_duration_seconds": seconds,
            "estimated_duration_minutes": round(seconds / 60, 2),
            "route_geometry": (
                {"type": "LineString", "coordinates": [[x, y] for x, y in self.coordinates]}
                if self.coordinates is not None
                else None
            ),
        }


class RoutingService:
    def __init__(self, graph=None):
        self.road_graph = RoadGraph(graph) if graph is not None else load_road_graph()
        self.max_snap_distance = settings.TRACKPULSE_MAX_SNAP_DISTANCE_METERS

    def validate_location(self, coordinates):
        try:
            latitude, longitude = map(float, coordinates)
        except (TypeError, ValueError, OverflowError):
            raise OutsideServiceArea("The location has invalid geographic coordinates.") from None
        if not (
            -90 <= latitude <= 90
            and -180 <= longitude <= 180
            and self.road_graph.boundary.covers(Point(longitude, latitude))
        ):
            raise OutsideServiceArea("The location is outside the supported service area.")
        return latitude, longitude

    def route(self, origin, destination, *, include_geometry=True):
        origin = self.validate_location(origin)
        destination = self.validate_location(destination)
        start = self._snap(origin)
        end = self._snap(destination)
        graph = self.road_graph.graph

        try:
            nodes = nx.shortest_path(graph, start, end, weight="travel_time", method="dijkstra")
        except nx.NetworkXNoPath:
            raise RouteNotFound("No driving route connects these locations.") from None

        distance = duration = 0.0
        geometry = [self._node_coordinates(start)] if include_geometry else None
        for u, v in zip(nodes, nodes[1:]):
            edge = min(graph[u][v].values(), key=lambda data: (data["travel_time"], data["length"]))
            distance += edge["length"]
            duration += edge["travel_time"]
            if geometry is not None:
                for position in self._edge_coordinates(u, v, edge):
                    if position != geometry[-1]:
                        geometry.append(position)

        if geometry is not None and len(geometry) == 1:
            # A GeoJSON LineString requires at least two positions.
            geometry.append(geometry[0])
        return RouteResult(distance, duration, tuple(geometry) if geometry is not None else None)

    def _snap(self, coordinates):
        node, offset = self.road_graph.snap(coordinates)
        if offset > self.max_snap_distance:
            raise RouteNotFound("A location is too far from the nearest driving road.")
        return node

    def _node_coordinates(self, node):
        data = self.road_graph.graph.nodes[node]
        return float(data["x"]), float(data["y"])

    def _edge_coordinates(self, u, v, edge):
        start, end = self._node_coordinates(u), self._node_coordinates(v)
        geometry = edge.get("geometry")
        if not isinstance(geometry, LineString) or geometry.is_empty:
            return start, end
        positions = [(float(point[0]), float(point[1])) for point in geometry.coords]
        if _endpoint_error(positions[-1], start) < _endpoint_error(positions[0], start):
            positions.reverse()
        # Use exact graph-node coordinates at the joins.
        return start, *positions[1:-1], end


def _endpoint_error(point, reference):
    return (point[0] - reference[0]) ** 2 + (point[1] - reference[1]) ** 2
