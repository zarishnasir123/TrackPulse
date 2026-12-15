import json
from math import ceil
from statistics import median
from time import perf_counter

from django.core.management.base import BaseCommand, CommandError

from tracking.routing import GraphUnavailable, OutsideServiceArea, RouteNotFound, RoutingService


class Command(BaseCommand):
    help = "Measure one road route's first-run and cached latency on the configured graph."

    def add_arguments(self, parser):
        parser.add_argument("origin_latitude", type=float)
        parser.add_argument("origin_longitude", type=float)
        parser.add_argument("destination_latitude", type=float)
        parser.add_argument("destination_longitude", type=float)
        parser.add_argument("--iterations", type=int, default=20)

    def handle(self, *args, **options):
        iterations = options["iterations"]
        if iterations < 1:
            raise CommandError("Iterations must be positive.")

        origin = (options["origin_latitude"], options["origin_longitude"])
        destination = (options["destination_latitude"], options["destination_longitude"])
        try:
            started = perf_counter()
            routing = RoutingService()
            route = routing.route(origin, destination)
            first_ms = (perf_counter() - started) * 1000

            timings = []
            for _ in range(iterations):
                started = perf_counter()
                routing.route(origin, destination)
                timings.append((perf_counter() - started) * 1000)
        except (GraphUnavailable, OutsideServiceArea, RouteNotFound) as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(json.dumps({
            "iterations": iterations,
            "first_route_ms": round(first_ms, 2),
            "cached_median_ms": round(median(timings), 2),
            "cached_p95_ms": round(sorted(timings)[ceil(len(timings) * 0.95) - 1], 2),
            "distance_km": route.as_dict()["distance_km"],
            "estimated_duration_seconds": route.as_dict()["estimated_duration_seconds"],
        }, indent=2))
