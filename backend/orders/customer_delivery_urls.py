from django.urls import path

from . import delivery_exception_views, views


app_name = "customer-deliveries"

urlpatterns = [
    path("<int:delivery_id>/cancel/", delivery_exception_views.cancel_delivery, name="cancel"),
    path("<int:delivery_id>/verification/generate/", views.generate_verification, name="generate-verification"),
]
