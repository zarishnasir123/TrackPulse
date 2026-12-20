from haversine import Unit, haversine


class GeoDistanceService:
    @staticmethod
    def distance_km(origin, destination):
        return haversine(origin, destination, unit=Unit.KILOMETERS)
