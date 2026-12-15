from django.urls import path

from . import views


urlpatterns = [
    path("", views.orders, name="orders"),
    path("<int:order_id>/", views.order_details, name="order-details"),
    path("<int:order_id>/cancel/", views.order_cancel, name="order-cancel"),
]
