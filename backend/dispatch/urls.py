from django.urls import path

from . import views


urlpatterns = [
    path("orders/", views.orders, name="dispatch-orders"),
    path("riders/", views.riders, name="dispatch-riders"),
]
