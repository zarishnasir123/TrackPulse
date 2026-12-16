from django.urls import path
from .views import api_docs, health_check, openapi_schema

app_name = "core"

urlpatterns = [
    path("health/", health_check, name="health-check"),
    path("schema/", openapi_schema, name="openapi-schema"),
    path("openapi.json", openapi_schema),
    path("docs/", api_docs, name="api-docs"),
]