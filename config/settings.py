"""
Django settings for Meet Halfway.

Every value that changes between machines (passwords, debug mode, allowed
hosts) is read from environment variables. docker-compose.yml passes them in
from the .env file, so no secrets are written in the code.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Helpers for reading environment variables
# ---------------------------------------------------------------------------
def env(name, default=None):
    """Return an environment variable, or stop with a clear error if a required one is missing."""
    value = os.environ.get(name, default)
    if value is None:
        raise ImproperlyConfigured(f"Missing required environment variable: {name}")
    return value


def env_bool(name, default=False):
    """Read a true/false style variable ("1", "true", "yes", "on" mean True)."""
    return env(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name, default=""):
    """Read a comma-separated variable into a list, skipping blanks."""
    return [item.strip() for item in env(name, default).split(",") if item.strip()]


# ---------------------------------------------------------------------------
# Core settings
# ---------------------------------------------------------------------------
SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env_bool("DJANGO_DEBUG", False)
if not DEBUG and SECRET_KEY.startswith("change-me"):
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY in .env to a long random value.")
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.gis",  # GeoDjango: spatial fields, lookups and functions
    # Third-party apps
    "rest_framework",
    "rest_framework_gis",  # GeoJSON serializers and bounding-box filter
    "django_filters",
    "drf_spectacular",  # OpenAPI schema and Swagger UI at /api/docs/
    # Project apps
    "meetups",
    "accounts",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


# ---------------------------------------------------------------------------
# Database: PostgreSQL with the PostGIS extension
# ---------------------------------------------------------------------------
DATABASES = {
    "default": {
        "ENGINE": "django.contrib.gis.db.backends.postgis",
        "NAME": env("POSTGRES_DB"),
        "USER": env("POSTGRES_USER"),
        "PASSWORD": env("POSTGRES_PASSWORD"),
        "HOST": env("POSTGRES_HOST", "db"),
        "PORT": env("POSTGRES_PORT", "5432"),
    }
}


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "meetups:map"
LOGOUT_REDIRECT_URL = "meetups:map"


# ---------------------------------------------------------------------------
# Language and time
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "en-gb"
TIME_ZONE = "Europe/Dublin"
USE_I18N = True
USE_TZ = True


# ---------------------------------------------------------------------------
# Static files (CSS, JavaScript)
# ---------------------------------------------------------------------------
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"  # filled by "manage.py collectstatic"

# Name of the service worker's cache. docker/deploy.sh sets it to the git
# commit, so each deploy makes browsers drop the files they cached before.
PWA_CACHE_VERSION = env("PWA_CACHE_VERSION", "dev")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------
# Stored in files so that every server process in the container shares it.
# Holds address-search results and the once-a-second limit for Nominatim.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": env("DJANGO_CACHE_DIR", "/tmp/meet-halfway-cache"),
    }
}


# ---------------------------------------------------------------------------
# Security
# ---------------------------------------------------------------------------
# These work over plain HTTP. Nginx adds the Content-Security-Policy header.
X_FRAME_OPTIONS = "DENY"           # the site can't be shown inside another site's frame
SECURE_CONTENT_TYPE_NOSNIFF = True
# OpenStreetMap's tile servers reject tile requests that have no Referer
# header. Django's default policy ("same-origin") would strip it, so use the
# browser default, which sends only the site's origin to other sites.
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

SESSION_COOKIE_HTTPONLY = True     # JavaScript can't read the login cookie
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 60 * 60 * 24 * 7  # stay logged in for a week
CSRF_COOKIE_HTTPONLY = True        # the page hands the CSRF token to JavaScript itself
CSRF_COOKIE_SAMESITE = "Lax"

# Nginx tells Django whether the browser connected over HTTPS.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Only for a site served over HTTPS: set these in .env when a certificate is added.
SESSION_COOKIE_SECURE = env_bool("DJANGO_SECURE_COOKIES", False)
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", False)
SECURE_REDIRECT_EXEMPT = [r"^healthz/$"]  # the container health check uses plain HTTP
SECURE_HSTS_SECONDS = int(env("DJANGO_SECURE_HSTS_SECONDS", "0"))


# ---------------------------------------------------------------------------
# Logging: everything goes to the container output (docker compose logs web)
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simple"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {
        "django": {"handlers": ["console"], "level": env("DJANGO_LOG_LEVEL", "INFO"), "propagate": False},
    },
}


# ---------------------------------------------------------------------------
# REST API (Django REST framework)
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    # Secure by default: endpoints need a logged-in user unless they say otherwise.
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ],
    # Limits per minute. Dragging a friend recalculates the meeting point live,
    # so logged-in users get plenty; address search has its own, lower limit.
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "120/min",
        "user": "300/min",
        "geocode": "30/min",
        # Per private link. A phone sends a position at most every 5 seconds.
        "live": "60/min",
    },
    # The client's address is in X-Forwarded-For. Locally there is one proxy
    # (Nginx); on the server Caddy sits in front of Nginx, so .env sets 2.
    "NUM_PROXIES": int(env("DRF_NUM_PROXIES", "1")),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
}

# API documentation (drf-spectacular)
SPECTACULAR_SETTINGS = {
    "TITLE": "Meet Halfway API",
    "DESCRIPTION": (
        "Find a fair meeting point for a group of friends in Dublin and the venues around it. "
        "Venues are public; everything else needs a logged-in user. "
        "Log in at /accounts/login/ before using \"Try it out\"."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,  # separate request and response schemas
}


# ---------------------------------------------------------------------------
# Map and data settings
# ---------------------------------------------------------------------------
# Starting view: Dublin city centre (the Spire, O'Connell Street) as (lat, lon).
MAP_DEFAULT_CENTER = (53.3498, -6.2603)
MAP_DEFAULT_ZOOM = 13

# Area the app covers: Greater Dublin, as (min lon, min lat, max lon, max lat).
SERVICE_AREA_BBOX = (-6.55, 53.18, -5.99, 53.64)

# OpenStreetMap venues, downloaded by "manage.py fetch_venues".
VENUES_GEOJSON_PATH = BASE_DIR / "data" / "dublin_venues.geojson"

# Most venues the API returns in one response (protects the server and the browser).
VENUE_LIST_LIMIT = 5000

# Venue search around a meeting point: at most this many results, and how many
# of the nearest venues to show when there are none within the radius.
VENUE_SEARCH_LIMIT = 100
VENUE_FALLBACK_COUNT = 5


# ---------------------------------------------------------------------------
# OpenStreetMap services: address search (Nominatim) and walking routes (OSRM)
# ---------------------------------------------------------------------------
# Both usage policies ask every app to identify itself.
OSM_USER_AGENT = env(
    "OSM_USER_AGENT",
    "MeetHalfway/2.0 (+https://github.com/gounianhao/Advanced_web_mapping_ca2)",
)

NOMINATIM_URL = env("NOMINATIM_URL", "https://nominatim.openstreetmap.org/search")
NOMINATIM_TIMEOUT_S = 8
NOMINATIM_MIN_INTERVAL_S = 1          # at most one request per second for the whole app
GEOCODE_CACHE_SECONDS = 60 * 60 * 24  # remember results for a day
GEOCODE_RESULT_LIMIT = 5

# The FOSSGIS OSRM server with the walking ("foot") profile. The profile is
# chosen by the server path; OSRM's URL still says "driving" after it.
ROUTING_URL = env("ROUTING_URL", "https://routing.openstreetmap.de/routed-foot/route/v1/driving")
ROUTING_TIMEOUT_S = 8
ROUTING_MIN_INTERVAL_S = 1          # at most one request per second for the whole app
ROUTING_CACHE_SECONDS = 60 * 60 * 24  # remember routes for a day
