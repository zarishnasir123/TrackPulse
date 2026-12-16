from django.urls import path

from . import views


app_name = "accounts"

urlpatterns = [
    path("csrf/", views.csrf, name="csrf"),
    path("register/", views.register, name="register"),
    path("login/", views.sign_in, name="login"),
    path("refresh/", views.refresh, name="refresh"),
    path("me/", views.current_user, name="me"),
    path("logout/", views.sign_out, name="logout"),
    path("logout-all/", views.sign_out_all, name="logout-all"),
    path("change-password/", views.update_password, name="change-password"),
    path("sessions/", views.sessions, name="sessions"),
    path("sessions/<uuid:session_id>/", views.revoke_session, name="revoke-session"),
]
