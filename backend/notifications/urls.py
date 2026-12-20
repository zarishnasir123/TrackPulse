from django.urls import path

from . import views


app_name = "notifications"

urlpatterns = [
    path("", views.list_notifications, name="list"),
    path("unread-count/", views.count_unread, name="unread-count"),
    path("read-all/", views.mark_all_read, name="read-all"),
    path("<int:notification_id>/read/", views.mark_read, name="read"),
]
