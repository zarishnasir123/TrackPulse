from django.urls import path

from . import views


app_name = "dispatch"

urlpatterns = [
    path("orders/", views.orders, name="orders"),
    path("orders/<int:order_id>/", views.order_detail, name="order-detail"),
    path("activity/", views.delivery_activity, name="activity"),
    path("riders/", views.riders, name="riders"),
    path("deliveries/<int:delivery_id>/candidates/", views.delivery_candidates, name="delivery-candidates"),
    path("routes/preview/", views.route_preview, name="route-preview"),
    path("jobs/", views.jobs, name="jobs"),
    path("jobs/<int:job_id>/", views.job_detail, name="job"),
    path("jobs/<int:job_id>/attempts/", views.job_attempts, name="job-attempts"),
    path("escalated/", views.escalated_jobs, name="escalated"),
    path("jobs/<int:job_id>/retry/", views.retry_job, name="job-retry"),
]
