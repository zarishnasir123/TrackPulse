from dataclasses import dataclass
from math import asin, cos, degrees, radians, sin

from haversine import Unit, haversine


# A lower bound on the library's mean Earth radius keeps the SQL filter conservative.
_EARTH_RADIUS_KM = 6371.0
_COORDINATE_MARGIN = 0.000001


@dataclass(frozen=True)
class BoundingBox:
    min_latitude: float
    max_latitude: float
    # An empty tuple means that the radius can reach all longitudes.
    longitude_ranges: tuple[tuple[float, float], ...]


class GeoDistanceService:
    @staticmethod
    def distance_km(origin, destination):
        return haversine(origin, destination, unit=Unit.KILOMETERS)

    @staticmethod
    def bounding_box(center, radius_km):
        latitude, longitude = center
        angle = radius_km / _EARTH_RADIUS_KM
        latitude_radians = radians(latitude)
        min_latitude = max(-90.0, degrees(latitude_radians - angle) - _COORDINATE_MARGIN)
        max_latitude = min(90.0, degrees(latitude_radians + angle) + _COORDINATE_MARGIN)

        if min_latitude == -90.0 or max_latitude == 90.0:
            return BoundingBox(min_latitude, max_latitude, ())

        longitude_delta = degrees(asin(min(1.0, sin(angle) / cos(latitude_radians))))
        west = longitude - longitude_delta - _COORDINATE_MARGIN
        east = longitude + longitude_delta + _COORDINATE_MARGIN
        if west < -180.0:
            longitude_ranges = ((west + 360.0, 180.0), (-180.0, east))
        elif east > 180.0:
            longitude_ranges = ((west, 180.0), (-180.0, east - 360.0))
        else:
            longitude_ranges = ((west, east),)

        return BoundingBox(min_latitude, max_latitude, longitude_ranges)
