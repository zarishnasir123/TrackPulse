from django.urls import path

from . import views


urlpatterns = [
    path("orders/", views.orders, name="dispatch-orders"),
    path("riders/", views.riders, name="dispatch-riders"),
    path("deliveries/<int:delivery_id>/candidates/", views.delivery_candidates, name="dispatch-delivery-candidates"),
    path("routes/preview/", views.route_preview, name="dispatch-route-preview"),
]
