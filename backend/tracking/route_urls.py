from django.urls import path

from .route_views import preview_route


app_name = "routes"

urlpatterns = [
    path("preview/", preview_route, name="preview"),
]
