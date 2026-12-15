from django.core.management.base import BaseCommand, CommandError

from tracking.road_graph import GraphUnavailable, prepare_road_graph


class Command(BaseCommand):
    help = "Download and save the configured OpenStreetMap driving network for local routing."

    def handle(self, *args, **options):
        try:
            path, nodes, edges = prepare_road_graph()
        except GraphUnavailable as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(
            f"Saved {nodes} road nodes and {edges} directed edges to {path}. "
            "Road data: © OpenStreetMap contributors (https://www.openstreetmap.org/copyright)."
        ))
