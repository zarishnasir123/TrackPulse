from django.urls import path

from orders import delivery_exception_views
from orders.delivery_actions import DELIVERY_ACTION_TARGETS

from . import delivery_views


app_name = "rider-deliveries"

urlpatterns = [
    path("", delivery_views.list_deliveries, name="list"),
    path("active/", delivery_views.active_delivery, name="active"),
    path("<int:delivery_id>/", delivery_views.delivery_detail, name="detail"),
    path("<int:delivery_id>/history/", delivery_views.delivery_detail, {"history": True}, name="history"),
    path("<int:delivery_id>/report-exception/", delivery_exception_views.report_exception, name="report-exception"),
    path("<int:delivery_id>/start-return/", delivery_exception_views.start_return, name="start-return"),
    path("<int:delivery_id>/confirm-return/", delivery_exception_views.confirm_return, name="confirm-return"),
    *[
        path(f"<int:delivery_id>/{action}/", delivery_views.delivery_action, {"action": action}, name=action)
        for action in DELIVERY_ACTION_TARGETS
    ],
]
