from django.urls import path

from . import views


app_name = "tracking"

urlpatterns = [
    path("me/", views.rider_profile, name="me"),
    path("me/go-online/", views.go_online, name="go-online"),
    path("me/go-offline/", views.go_offline, name="go-offline"),
    path("me/location/", views.rider_location, name="location"),
]
