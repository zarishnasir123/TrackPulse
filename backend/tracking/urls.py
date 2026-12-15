from django.urls import path

from . import views


urlpatterns = [
    path("me/", views.rider_profile, name="rider-profile"),
    path("me/go-online/", views.go_online, name="rider-go-online"),
    path("me/go-offline/", views.go_offline, name="rider-go-offline"),
    path("me/location/", views.rider_location, name="rider-location"),
]
