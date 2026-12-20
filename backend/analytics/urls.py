from django.urls import path

from . import views


app_name = "analytics"

urlpatterns = [
    path("overview/", views.overview, name="overview"),
    path("daily/", views.daily, name="daily"),
    path("riders/", views.riders, name="riders"),
    path("activity/", views.activity, name="activity"),
]
