"""
Settings that every environment shares. Use development or production, never this module alone.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/topics/settings/

For the full list of settings and their values, see
https://docs.djangoproject.com/en/5.2/ref/settings/
"""
import os
from datetime import timedelta
from math import isfinite
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]

# Debug mode, the allowed hosts and everything about HTTPS differ per environment: see development.py and production.py.


# Application definition

INSTALLED_APPS = [
    # Must be first: it replaces runserver with an ASGI server, which WebSockets need.
    "daphne",
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
     # TrackPulse apps
    "accounts",
    "orders",
    "dispatch",
    "tracking",
    "live",
    "events",
    "notifications",
    "analytics",
    "core",
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    "accounts.authentication.JWTAuthenticationMiddleware",
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'


# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ["DB_NAME"],
        "USER": os.environ["DB_USER"],
        "PASSWORD": os.environ["DB_PASSWORD"],
        "HOST": os.getenv("DB_HOST", "localhost"),
        "PORT": os.getenv("DB_PORT", "5432"),
    }
}


# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/5.2/topics/i18n/

LANGUAGE_CODE = 'en-us'

TIME_ZONE = "Asia/Karachi"

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/5.2/howto/static-files/

STATIC_URL = 'static/'

# Default primary key field type
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

AUTH_USER_MODEL = "accounts.User"


# Django admin sessions and CSRF protection for browser requests.
CSRF_COOKIE_HTTPONLY = True
CSRF_FAILURE_VIEW = "core.views.csrf_failure"

TRACKPULSE_JWT_SIGNING_KEY = os.getenv("TRACKPULSE_JWT_SIGNING_KEY", "")
if len(TRACKPULSE_JWT_SIGNING_KEY.encode("utf-8")) < 32 or TRACKPULSE_JWT_SIGNING_KEY == SECRET_KEY:
    raise ImproperlyConfigured(
        "Set TRACKPULSE_JWT_SIGNING_KEY to a distinct random key of at least 32 bytes."
    )
TRACKPULSE_JWT_ISSUER = "trackpulse"
TRACKPULSE_JWT_AUDIENCE = "trackpulse-api"
TRACKPULSE_ACCESS_TOKEN_LIFETIME = timedelta(minutes=15)
TRACKPULSE_REFRESH_TOKEN_LIFETIME = timedelta(days=7)

TRACKPULSE_REFRESH_COOKIE_NAME = "trackpulse_refresh"
TRACKPULSE_REFRESH_COOKIE_PATH = "/api/auth/refresh/"

# Maximum attempts and window duration in seconds, per direct client IP.
AUTH_RATE_LIMITS = {
    "login": (10, 60),
    "refresh": (30, 60),
    "register": (5, 300),
}



# Geospatial routing only reads the prepared local graph at request time.
TRACKPULSE_SERVICE_AREA = os.getenv("TRACKPULSE_SERVICE_AREA", "Gujranwala, Punjab, Pakistan")
TRACKPULSE_ROAD_NETWORK_TYPE = os.getenv("TRACKPULSE_ROAD_NETWORK_TYPE", "drive")
TRACKPULSE_ROAD_GRAPH_PATH = (
    BASE_DIR / Path(os.getenv("TRACKPULSE_ROAD_GRAPH_PATH", ".data/road-network.graphml")).expanduser()
).resolve()
TRACKPULSE_OSM_OVERPASS_URL = os.getenv("TRACKPULSE_OSM_OVERPASS_URL", "https://overpass-api.de/api")
TRACKPULSE_RIDER_RANKING_ORDER = ("duration_seconds", "distance_m", "rider_id")

try:
    TRACKPULSE_SEARCH_RADII_KM = tuple(
        float(value.strip()) for value in os.getenv("TRACKPULSE_SEARCH_RADII_KM", "3,6,10").split(",")
    )
    TRACKPULSE_GPS_FRESHNESS_SECONDS = int(os.getenv("TRACKPULSE_GPS_FRESHNESS_SECONDS", "15"))
    TRACKPULSE_MAX_SHORTLISTED_RIDERS = int(os.getenv("TRACKPULSE_MAX_SHORTLISTED_RIDERS", "10"))
    TRACKPULSE_MAX_SNAP_DISTANCE_METERS = float(os.getenv("TRACKPULSE_MAX_SNAP_DISTANCE_METERS", "1000"))
    TRACKPULSE_OSM_REQUEST_TIMEOUT_SECONDS = int(os.getenv("TRACKPULSE_OSM_REQUEST_TIMEOUT_SECONDS", "60"))
except ValueError as exc:
    raise ImproperlyConfigured("TrackPulse geospatial numeric settings are invalid.") from exc

if (
    not all(isfinite(radius) and radius > 0 for radius in TRACKPULSE_SEARCH_RADII_KM)
    or tuple(sorted(set(TRACKPULSE_SEARCH_RADII_KM))) != TRACKPULSE_SEARCH_RADII_KM
):
    raise ImproperlyConfigured("TRACKPULSE_SEARCH_RADII_KM must be strictly increasing positive radii.")
if (
    TRACKPULSE_GPS_FRESHNESS_SECONDS <= 0
    or TRACKPULSE_MAX_SHORTLISTED_RIDERS <= 0
    or not isfinite(TRACKPULSE_MAX_SNAP_DISTANCE_METERS)
    or TRACKPULSE_MAX_SNAP_DISTANCE_METERS <= 0
    or TRACKPULSE_OSM_REQUEST_TIMEOUT_SECONDS <= 0
):
    raise ImproperlyConfigured("TrackPulse geospatial limits must be positive.")


# Delivery arrival checks are independent of dispatch candidate freshness.
try:
    TRACKPULSE_GEOFENCE_RADIUS_METERS = float(os.getenv("TRACKPULSE_GEOFENCE_RADIUS_METERS", "100"))
    TRACKPULSE_GEOFENCE_MAX_AGE_SECONDS = int(os.getenv("TRACKPULSE_GEOFENCE_MAX_AGE_SECONDS", "30"))
    TRACKPULSE_GEOFENCE_MAX_ACCURACY_METERS = float(os.getenv("TRACKPULSE_GEOFENCE_MAX_ACCURACY_METERS", "50"))
    TRACKPULSE_POD_EXPIRY_SECONDS = int(os.getenv("TRACKPULSE_POD_EXPIRY_SECONDS", "300"))
    TRACKPULSE_POD_MAX_ATTEMPTS = int(os.getenv("TRACKPULSE_POD_MAX_ATTEMPTS", "5"))
    TRACKPULSE_POD_GENERATION_LIMIT = int(os.getenv("TRACKPULSE_POD_GENERATION_LIMIT", "3"))
    TRACKPULSE_POD_RATE_WINDOW_SECONDS = int(os.getenv("TRACKPULSE_POD_RATE_WINDOW_SECONDS", "900"))
except ValueError as exc:
    raise ImproperlyConfigured("TrackPulse geofence and proof limits must be numeric.") from exc

if (
    not all(isfinite(limit) and limit > 0 for limit in (
        TRACKPULSE_GEOFENCE_RADIUS_METERS, TRACKPULSE_GEOFENCE_MAX_ACCURACY_METERS,
    ))
    or TRACKPULSE_GEOFENCE_MAX_AGE_SECONDS <= 0
    or TRACKPULSE_POD_EXPIRY_SECONDS <= 0
    or not 1 <= TRACKPULSE_POD_MAX_ATTEMPTS <= 100
    or TRACKPULSE_POD_GENERATION_LIMIT <= 0
    or TRACKPULSE_POD_RATE_WINDOW_SECONDS < TRACKPULSE_POD_EXPIRY_SECONDS
):
    raise ImproperlyConfigured("TrackPulse geofence and proof limits are out of range.")

TRACKPULSE_POD_SECRET = os.getenv("TRACKPULSE_POD_SECRET", "")
if TRACKPULSE_POD_SECRET and (
    len(TRACKPULSE_POD_SECRET.encode()) < 32
    or TRACKPULSE_POD_SECRET in (SECRET_KEY, TRACKPULSE_JWT_SIGNING_KEY)
):
    raise ImproperlyConfigured("Set TRACKPULSE_POD_SECRET to a distinct random key of at least 32 bytes.")


LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"dispatch_json": {"()": "dispatch.worker_logging.DispatchLogFormatter"}},
    "handlers": {
        "dispatch_console": {
            "class": "logging.StreamHandler",
            "formatter": "dispatch_json",
        },
    },
    "loggers": {
        "dispatch": {"handlers": ["dispatch_console"], "level": "INFO", "propagate": False},
        "events": {"handlers": ["dispatch_console"], "level": "INFO", "propagate": False},
        "tracking": {"handlers": ["dispatch_console"], "level": "INFO", "propagate": False},
        "live": {"handlers": ["dispatch_console"], "level": "INFO", "propagate": False},
        "orders.delivery_exceptions": {"handlers": ["dispatch_console"], "level": "INFO", "propagate": False},
    },
}


# The dispatch worker uses database timestamps for delayed work and crash recovery.
# Enable automatic offers on environments running both dispatch and offer expiry workers.
TRACKPULSE_ENABLE_DISPATCH_OFFERS = os.getenv("TRACKPULSE_ENABLE_DISPATCH_OFFERS", "False").lower() == "true"
try:
    TRACKPULSE_DISPATCH_RETRY_SECONDS = int(os.getenv("TRACKPULSE_DISPATCH_RETRY_SECONDS", "15"))
    TRACKPULSE_DISPATCH_DEADLINE_SECONDS = int(os.getenv("TRACKPULSE_DISPATCH_DEADLINE_SECONDS", "120"))
    TRACKPULSE_DISPATCH_LEASE_SECONDS = int(os.getenv("TRACKPULSE_DISPATCH_LEASE_SECONDS", "60"))
    TRACKPULSE_RIDER_RESERVATION_SECONDS = int(os.getenv("TRACKPULSE_RIDER_RESERVATION_SECONDS", "30"))
    TRACKPULSE_RIDER_OFFER_POLL_SECONDS = int(os.getenv("TRACKPULSE_RIDER_OFFER_POLL_SECONDS", "3"))
    TRACKPULSE_DISPATCH_POLL_SECONDS = float(os.getenv("TRACKPULSE_DISPATCH_POLL_SECONDS", "1"))
except ValueError as exc:
    raise ImproperlyConfigured("TrackPulse dispatch timing settings are invalid.") from exc

if (
    TRACKPULSE_DISPATCH_RETRY_SECONDS <= 0
    or TRACKPULSE_DISPATCH_DEADLINE_SECONDS <= 0
    or TRACKPULSE_DISPATCH_LEASE_SECONDS <= 0
    or TRACKPULSE_RIDER_RESERVATION_SECONDS <= 0
    or TRACKPULSE_RIDER_OFFER_POLL_SECONDS <= 0
    or not isfinite(TRACKPULSE_DISPATCH_POLL_SECONDS)
    or TRACKPULSE_DISPATCH_POLL_SECONDS <= 0
):
    raise ImproperlyConfigured("TrackPulse dispatch timings must be positive.")



# Kafka distributes events that are already saved in PostgreSQL. It never decides business state.
KAFKA_BOOTSTRAP_SERVERS = os.getenv(
    "KAFKA_BOOTSTRAP_SERVERS", "127.0.0.1:39092,127.0.0.1:49092,127.0.0.1:59092"
)
KAFKA_ORDER_TOPIC = os.getenv("KAFKA_ORDER_TOPIC", "order-events")
KAFKA_DISPATCH_TOPIC = os.getenv("KAFKA_DISPATCH_TOPIC", "dispatch-events")
KAFKA_DELIVERY_TOPIC = os.getenv("KAFKA_DELIVERY_TOPIC", "delivery-events")
KAFKA_LOCATION_TOPIC = os.getenv("KAFKA_LOCATION_TOPIC", "location-events")

# A publisher owns an event until its lease ends. The lease must outlast one full attempt,
# otherwise a second worker would take over while the first is still waiting for Kafka.
try:
    KAFKA_PUBLISH_TIMEOUT_SECONDS = int(os.getenv("KAFKA_PUBLISH_TIMEOUT_SECONDS", "10"))
    KAFKA_PUBLISH_LEASE_SECONDS = int(os.getenv("KAFKA_PUBLISH_LEASE_SECONDS", "30"))
    KAFKA_PUBLISH_MAX_ATTEMPTS = int(os.getenv("KAFKA_PUBLISH_MAX_ATTEMPTS", "5"))
    KAFKA_PUBLISH_RETRY_SECONDS = int(os.getenv("KAFKA_PUBLISH_RETRY_SECONDS", "5"))
    KAFKA_PUBLISH_RETRY_MAX_SECONDS = int(os.getenv("KAFKA_PUBLISH_RETRY_MAX_SECONDS", "300"))
except ValueError as exc:
    raise ImproperlyConfigured("Kafka publishing settings must be whole numbers.") from exc

if (
    KAFKA_PUBLISH_TIMEOUT_SECONDS <= 0
    or KAFKA_PUBLISH_MAX_ATTEMPTS <= 0
    or KAFKA_PUBLISH_RETRY_SECONDS <= 0
    or KAFKA_PUBLISH_RETRY_MAX_SECONDS < KAFKA_PUBLISH_RETRY_SECONDS
):
    raise ImproperlyConfigured("Kafka publishing settings are out of range.")
if KAFKA_PUBLISH_LEASE_SECONDS < 2 * KAFKA_PUBLISH_TIMEOUT_SECONDS:
    raise ImproperlyConfigured("KAFKA_PUBLISH_LEASE_SECONDS must be at least twice KAFKA_PUBLISH_TIMEOUT_SECONDS.")

# Messages that a consumer group could not handle go to the group's own topic.
KAFKA_NOTIFICATIONS_DLQ_TOPIC = os.getenv("KAFKA_NOTIFICATIONS_DLQ_TOPIC", "notifications-dlq")
KAFKA_ANALYTICS_DLQ_TOPIC = os.getenv("KAFKA_ANALYTICS_DLQ_TOPIC", "analytics-dlq")
KAFKA_TRACKING_DLQ_TOPIC = os.getenv("KAFKA_TRACKING_DLQ_TOPIC", "tracking-dlq")

# Waiting times between attempts. Two waits mean three attempts, then the message is given up.
# A waiting consumer does not poll, and Kafka removes it from the group after five minutes.
try:
    KAFKA_CONSUMER_RETRY_SECONDS = tuple(
        int(value.strip()) for value in os.getenv("KAFKA_CONSUMER_RETRY_SECONDS", "5,10").split(",")
    )
except ValueError as exc:
    raise ImproperlyConfigured("KAFKA_CONSUMER_RETRY_SECONDS must be a list of whole numbers.") from exc
if min(KAFKA_CONSUMER_RETRY_SECONDS) <= 0 or sum(KAFKA_CONSUMER_RETRY_SECONDS) > 120:
    raise ImproperlyConfigured("KAFKA_CONSUMER_RETRY_SECONDS must be positive and add up to at most 120 seconds.")

# GPS readings go straight to Kafka. A phone that gets no answer in time simply sends the reading again.
# Redis holds the newest position of every rider, PostgreSQL only one sample per interval.
REDIS_URL = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
try:
    KAFKA_TELEMETRY_TIMEOUT_SECONDS = int(os.getenv("KAFKA_TELEMETRY_TIMEOUT_SECONDS", "3"))
    REDIS_TIMEOUT_SECONDS = float(os.getenv("REDIS_TIMEOUT_SECONDS", "0.5"))
    TRACKPULSE_LOCATION_HISTORY_SECONDS = int(os.getenv("TRACKPULSE_LOCATION_HISTORY_SECONDS", "30"))
    TRACKPULSE_LOCATION_CACHE_SECONDS = int(os.getenv("TRACKPULSE_LOCATION_CACHE_SECONDS", "60"))
    TRACKPULSE_LIVE_TICKET_SECONDS = int(os.getenv("TRACKPULSE_LIVE_TICKET_SECONDS", "30"))
    TRACKPULSE_LIVE_REFRESH_SECONDS = int(os.getenv("TRACKPULSE_LIVE_REFRESH_SECONDS", "15"))
except ValueError as exc:
    raise ImproperlyConfigured("Live location settings must be numbers.") from exc
if (
    KAFKA_TELEMETRY_TIMEOUT_SECONDS <= 0
    or not isfinite(REDIS_TIMEOUT_SECONDS)
    or REDIS_TIMEOUT_SECONDS <= 0
    or TRACKPULSE_LOCATION_HISTORY_SECONDS < 0
    or TRACKPULSE_LOCATION_CACHE_SECONDS <= 0
    or TRACKPULSE_LIVE_TICKET_SECONDS <= 0
    or TRACKPULSE_LIVE_REFRESH_SECONDS <= 0
):
    raise ImproperlyConfigured("Live location settings are out of range.")

# The channel layer carries live updates from the Kafka worker to the web server. It uses the same
# Redis server as the positions, but its own keys.
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [{
                "address": REDIS_URL,
                "socket_connect_timeout": REDIS_TIMEOUT_SECONDS,
                # An open page waits for messages in steps of 5 seconds. The client's default timeout is
                # just as short, and would close every page that gets no update for that long.
                "socket_timeout": 15,
            }],
            "prefix": "trackpulse:live",
            # An update that could not be delivered for this many seconds is out of date.
            "expiry": 10,
        },
    },
}

TEST_RUNNER = "core.test_runner.TrackPulseTestRunner"
