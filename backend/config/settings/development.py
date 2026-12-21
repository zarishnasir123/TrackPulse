"""Settings for a developer's own computer: debug pages, plain HTTP and only this computer as host."""
import os

from .base import *  # noqa: F403

DEBUG = os.getenv("DJANGO_DEBUG", "True").lower() == "true"

ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

# Plain HTTP on this computer. Without debug mode the cookies are secure, as on a server.
SECURE_SSL_REDIRECT = not DEBUG
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
TRACKPULSE_REFRESH_COOKIE_SECURE = not DEBUG
