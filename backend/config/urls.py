from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/", include("accounts.urls")),
    path("api/orders/", include("orders.urls")),
    path("api/riders/", include("tracking.urls")),
    path("api/dispatch/", include("dispatch.urls")),
    path("api/", include("core.urls")),
]