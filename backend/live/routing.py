"""WebSocket addresses. The HTTP addresses are in urls.py."""
from django.urls import path

from .consumers import DeliveryTrackingConsumer, FleetTrackingConsumer

websocket_urlpatterns = [
    path("ws/tracking/<int:delivery_id>/", DeliveryTrackingConsumer.as_asgi()),
    path("ws/fleet/", FleetTrackingConsumer.as_asgi()),
]
