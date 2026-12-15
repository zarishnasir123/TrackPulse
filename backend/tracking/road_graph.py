"""Prepare the road graph offline and reuse it across routing requests."""

from functools import lru_cache
from math import isfinite
from numbers import Real
from pathlib import Path
from stat import S_ISREG
from tempfile import NamedTemporaryFile
from threading import Lock

import networkx as nx
from django.conf import settings
from pyproj import CRS
from pyproj.exceptions import CRSError
from shapely import wkt
from shapely.errors import GEOSException
from shapely.geometry import MultiPolygon, Polygon


ROAD_SPEEDS_KPH = {
    "motorway": 90,
    "trunk": 65,
    "primary": 45,
    "secondary": 35,
    "tertiary": 30,
    "unclassified": 25,
    "residential": 25,
    "service": 15,
    "living_street": 10,
}
FALLBACK_SPEED_KPH = 25
EARTH_RADIUS_METERS = 6_371_008.8
OSM_USER_AGENT = "TrackPulse/0.8 (+https://github.com/zarishnasir123/TrackPulse)"
_graph_load_lock = Lock()


class GraphUnavailable(Exception):
    pass


class RoadGraph:
    def __init__(self, graph):
        import numpy as np
        from sklearn.neighbors import BallTree

        if not isinstance(graph, nx.MultiDiGraph) or not graph.number_of_edges():
            raise GraphUnavailable("The road network must contain directed driving edges.")
        try:
            crs = CRS.from_user_input(graph.graph.get("crs", "EPSG:4326"))
            boundary = wkt.loads(graph.graph["service_area_wkt"])
            self.nodes = tuple(node for node, degree in graph.degree if degree)
            coordinates = [
                (float(graph.nodes[node]["y"]), float(graph.nodes[node]["x"]))
                for node in self.nodes
            ]
        except (CRSError, GEOSException, KeyError, TypeError, ValueError, OverflowError) as exc:
            raise GraphUnavailable("The road network is missing valid geographic metadata.") from exc

        if (
            not crs.equals("EPSG:4326", ignore_axis_order=True)
            or not isinstance(boundary, (Polygon, MultiPolygon))
            or boundary.is_empty
            or not boundary.is_valid
        ):
            raise GraphUnavailable("The road network has an invalid WGS84 service area.")
        if any(not (-90 <= latitude <= 90 and -180 <= longitude <= 180) for latitude, longitude in coordinates):
            raise GraphUnavailable("The road network has invalid WGS84 node coordinates.")
        if any(
            not _valid_edge_weight(data.get("length"))
            or not _valid_edge_weight(data.get("travel_time"))
            for _, _, data in graph.edges(data=True)
        ):
            raise GraphUnavailable("The road network has invalid lengths or travel times.")

        self.graph = graph
        self.boundary = boundary
        self._index = BallTree(np.radians(coordinates), metric="haversine")

    def snap(self, coordinates):
        """Return the nearest node and its great-circle offset in meters."""
        import numpy as np

        offsets, indices = self._index.query(np.radians([coordinates]), k=1)
        return self.nodes[indices[0, 0]], float(offsets[0, 0]) * EARTH_RADIUS_METERS


def _valid_edge_weight(value):
    try:
        return isinstance(value, Real) and not isinstance(value, bool) and value >= 0 and isfinite(value)
    except OverflowError:
        return False


def _file_identity(path):
    try:
        info = path.stat()
        if not S_ISREG(info.st_mode):
            raise OSError("Not a regular file")
        return info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns
    except OSError as exc:
        raise GraphUnavailable(
            "The local road graph is unavailable. Run prepare_road_graph."
        ) from exc


@lru_cache(maxsize=2)
def _read_cached_graph(path, file_identity):
    import osmnx as ox

    try:
        graph = ox.io.load_graphml(
            filepath=path, edge_dtypes={"length": float, "travel_time": float}
        )
    except Exception as exc:
        # NetworkX and OSMnx can raise several parser and conversion errors.
        raise GraphUnavailable("The local road graph could not be read.") from exc
    return RoadGraph(graph)


def load_road_graph(path=None):
    path = Path(path if path is not None else settings.TRACKPULSE_ROAD_GRAPH_PATH).resolve()
    with _graph_load_lock:
        for _ in range(2):
            identity = _file_identity(path)
            result = _read_cached_graph(path, identity)
            if _file_identity(path) == identity:
                return result
    raise GraphUnavailable("The road graph changed while it was being loaded. Retry shortly.")


def prepare_road_graph():
    """Download the configured city's public driving graph and replace the local file."""
    import osmnx as ox

    path = Path(settings.TRACKPULSE_ROAD_GRAPH_PATH).resolve()
    service_area = settings.TRACKPULSE_SERVICE_AREA
    network_type = settings.TRACKPULSE_ROAD_NETWORK_TYPE
    tmp_path = None
    download_settings = {
        "http_user_agent": OSM_USER_AGENT,
        "cache_folder": path.parent / "osm-cache",
        "requests_timeout": getattr(settings, "TRACKPULSE_OSM_REQUEST_TIMEOUT_SECONDS", 60),
        "overpass_url": getattr(settings, "TRACKPULSE_OSM_OVERPASS_URL", "https://overpass-api.de/api"),
    }
    original_settings = {name: getattr(ox.settings, name) for name in download_settings}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        for name, value in download_settings.items():
            setattr(ox.settings, name, value)
        region = ox.geocoder.geocode_to_gdf(service_area).to_crs("EPSG:4326")
        boundary = region.geometry.union_all()
        if (
            not isinstance(boundary, (Polygon, MultiPolygon))
            or not boundary.is_valid
            or boundary.is_empty
        ):
            raise GraphUnavailable("OpenStreetMap did not return a valid service-area polygon.")

        graph = ox.graph.graph_from_polygon(
            boundary, network_type=network_type, retain_all=True
        )
        graph = ox.routing.add_edge_speeds(
            graph, hwy_speeds=ROAD_SPEEDS_KPH, fallback=FALLBACK_SPEED_KPH
        )
        graph = ox.routing.add_edge_travel_times(graph)
        graph.graph["service_area_wkt"] = boundary.wkt
        graph.graph["trackpulse_service_area"] = service_area
        graph.graph["trackpulse_network_type"] = network_type

        RoadGraph(graph)
        with NamedTemporaryFile(dir=path.parent, suffix=".graphml", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        ox.io.save_graphml(graph, filepath=tmp_path)
        tmp_path.replace(path)
    except GraphUnavailable:
        raise
    except Exception as exc:
        raise GraphUnavailable("Could not prepare the OpenStreetMap road graph.") from exc
    finally:
        for name, value in original_settings.items():
            setattr(ox.settings, name, value)
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)

    return path, graph.number_of_nodes(), graph.number_of_edges()
