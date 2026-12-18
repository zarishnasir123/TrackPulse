from django.urls import path

from . import delivery_exception_views


app_name = "dispatcher-exceptions"

urlpatterns = [
    path("delivery-exceptions/", delivery_exception_views.list_exceptions, name="list"),
    path("exceptions/<int:exception_id>/resolve/", delivery_exception_views.resolve_exception, name="resolve"),
]
