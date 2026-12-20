from django.urls import path

from . import views


app_name = "live"

urlpatterns = [
    path("deliveries/<int:delivery_id>/ticket/", views.delivery_ticket, name="delivery-ticket"),
    path("fleet/ticket/", views.fleet_ticket, name="fleet-ticket"),
    path("updates/ticket/", views.updates_ticket, name="updates-ticket"),
]
