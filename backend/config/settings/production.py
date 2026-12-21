"""
Settings for the server, behind Nginx, which ends HTTPS and forwards to Daphne on 127.0.0.1.

Everything that differs per installation comes from the environment, which the systemd units read
from one file. The server refuses to start when something important is missing, instead of running
in an unsafe way.
"""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import BASE_DIR, LOGGING, TRACKPULSE_POD_SECRET


def env_list(name):
    return [item.strip() for item in os.getenv(name, "").split(",") if item.strip()]


DEBUG = False

# The domain of the site, such as "trackpulse.example.com". WebSockets check the browser's origin against it too.
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("Set DJANGO_ALLOWED_HOSTS to the domain of the site.")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS") or [f"https://{host.lstrip('.')}" for host in ALLOWED_HOSTS]

# Nginx ends HTTPS and says so in this header. Without it, every request would look like plain HTTP.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
# A check of the server itself, over plain HTTP on 127.0.0.1, is no visitor that needs HTTPS.
SECURE_REDIRECT_EXEMPT = [r"^api/health/$"]
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
TRACKPULSE_REFRESH_COOKIE_SECURE = True
# Browsers then refuse plain HTTP for this long. Start small, because a long time locks visitors out
# if HTTPS ever breaks, and raise it once HTTPS has worked for some weeks.
SECURE_HSTS_SECONDS = int(os.getenv("DJANGO_HSTS_SECONDS", "3600"))
# Everything of TrackPulse lives on one host, so its subdomains can never need plain HTTP.
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
# Preloading is a promise to all browsers that lasts for years. Decide about it once HTTPS has run
# for a while, not before the first deployment.
SILENCED_SYSTEM_CHECKS = ["security.W021"]

# collectstatic copies the files of the admin and of the API docs here, and Nginx serves them.
STATIC_ROOT = Path(os.getenv("DJANGO_STATIC_ROOT", str(BASE_DIR / "staticfiles")))

if not TRACKPULSE_POD_SECRET:
    raise ImproperlyConfigured("Set TRACKPULSE_POD_SECRET. Without it no parcel can be handed over.")

# Everything a service writes goes to the journal of systemd, which keeps the time and the service name.
LOGGING = {
    **LOGGING,
    "handlers": {**LOGGING["handlers"], "console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {**LOGGING["loggers"], "django": {"handlers": ["console"], "level": "INFO", "propagate": False}},
}
