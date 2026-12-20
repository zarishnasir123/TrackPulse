from django.urls import path

from . import offer_views, views


app_name = "tracking"

urlpatterns = [
    path("me/", views.rider_profile, name="me"),
    path("me/go-online/", views.go_online, name="go-online"),
    path("me/go-offline/", views.go_offline, name="go-offline"),
    path("me/location/", views.rider_location, name="location"),
    path("me/performance/", views.own_performance, name="performance"),
    path("offers/", offer_views.list_offers, name="offers"),
    path("offers/active/", offer_views.offer_detail, name="active-offer"),
    path("offers/<uuid:offer_id>/", offer_views.offer_detail, name="offer-detail"),
    path("offers/<uuid:offer_id>/accept/", offer_views.accept_delivery_offer, name="accept-offer"),
    path("offers/<uuid:offer_id>/reject/", offer_views.reject_delivery_offer, name="reject-offer"),
]
