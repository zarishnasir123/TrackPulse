from django.apps import AppConfig


class LiveConfig(AppConfig):
    """Live updates for browsers over WebSockets. It has no models of its own."""

    name = "live"
