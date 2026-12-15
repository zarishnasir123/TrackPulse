from django.urls import path

from . import views


urlpatterns = [
    path("csrf/", views.csrf, name="auth-csrf"),
    path("register/", views.register, name="auth-register"),
    path("login/", views.sign_in, name="auth-login"),
    path("refresh/", views.refresh, name="auth-refresh"),
    path("me/", views.current_user, name="auth-me"),
    path("logout/", views.sign_out, name="auth-logout"),
    path("logout-all/", views.sign_out_all, name="auth-logout-all"),
    path("change-password/", views.update_password, name="auth-change-password"),
    path("sessions/", views.sessions, name="auth-sessions"),
    path("sessions/<uuid:session_id>/", views.revoke_session, name="auth-revoke-session"),
]
