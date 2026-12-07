"""
Polite requests to free OpenStreetMap services (Nominatim and the OSRM
routing server).

Both services are run by volunteers and ask every app to:

* send a User-Agent that identifies the app (settings.OSM_USER_AGENT);
* keep to a low request rate: here at most one request per interval for the
  whole app, counted per service through the shared cache;
* cache answers (done by the callers, which know what to cache).
"""

import time

import requests
from django.conf import settings
from django.core.cache import cache

MAX_WAIT_S = 3  # how long a request waits for its turn before giving up


class ServiceError(Exception):
    """The service could not be reached or sent back something unusable."""


class ServiceBusy(Exception):
    """Too many requests at the same moment; try again shortly."""


def _wait_for_turn(rate_key, min_interval_s):
    """Wait until the app may call this service again (at most once per interval)."""
    deadline = time.monotonic() + MAX_WAIT_S
    # cache.add only stores the key if it isn't there already, and the key
    # expires after the interval, so only one request per interval gets through.
    while not cache.add(rate_key, True, timeout=min_interval_s):
        if time.monotonic() >= deadline:
            raise ServiceBusy
        time.sleep(0.2)


def polite_get(url, *, params=None, rate_key, min_interval_s, timeout_s):
    """GET a JSON answer from an OpenStreetMap service, keeping to its usage policy."""
    _wait_for_turn(rate_key, min_interval_s)
    try:
        response = requests.get(
            url,
            params=params,
            headers={"User-Agent": settings.OSM_USER_AGENT, "Accept-Language": "en"},
            timeout=timeout_s,
        )
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError) as error:
        raise ServiceError(str(error)) from error
