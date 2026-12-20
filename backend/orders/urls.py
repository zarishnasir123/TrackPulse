from django.urls import path

from . import views


app_name = "orders"

urlpatterns = [
    path("", views.orders, name="orders"),
    path("summary/", views.order_summary, name="summary"),
    path("<int:order_id>/", views.order_details, name="detail"),
    path("<int:order_id>/cancel/", views.order_cancel, name="cancel"),
]
