from django.contrib import admin
from django.urls import path, include

from orders.delivery_exception_views import dispatcher_dashboard
from orders.views import customer_dashboard
from tracking.views import rider_dashboard

urlpatterns = [
    path("rider/dashboard/", rider_dashboard, name="rider-dashboard"),
    path("customer/dashboard/", customer_dashboard, name="customer-dashboard"),
    path("dispatcher/dashboard/", dispatcher_dashboard, name="dispatcher-dashboard"),
    path("admin/", admin.site.urls),
    path("api/auth/", include("accounts.urls")),
    path("api/orders/", include("orders.urls")),
    path("api/riders/", include("tracking.urls")),
    path("api/rider/deliveries/", include("tracking.delivery_urls")),
    path("api/customer/deliveries/", include("orders.customer_delivery_urls")),
    path("api/dispatch/", include("dispatch.urls")),
    path("api/dispatcher/", include("orders.dispatcher_exception_urls")),
    path("api/live/", include("live.urls")),
    path("api/notifications/", include("notifications.urls")),
    path("api/analytics/", include("analytics.urls")),
    path("api/routes/", include("tracking.route_urls")),
    path("api/", include("core.urls")),
]