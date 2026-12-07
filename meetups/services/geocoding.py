"""
Address search with OpenStreetMap's Nominatim service.

The browser never calls Nominatim itself. It calls GET /api/geocode/?q=...
and this module forwards the search, which lets the app follow the Nominatim
usage policy (https://operations.osmfoundation.org/policies/nominatim/):

* every request sends a User-Agent that identifies the app (osm_http);
* the whole app makes at most one request per second (osm_http);
* results are cached, so a repeated search never reaches Nominatim;
* the page only searches when the user presses Enter (no search-as-you-type).

Results are limited to the Greater Dublin service area.
"""

import hashlib

from django.conf import settings
from django.core.cache import cache

from ..validators import in_service_area
from . import osm_http

RATE_LIMIT_KEY = "geocode:last-request"


class GeocodingError(Exception):
    """Nominatim could not be reached or sent back something unusable."""


class GeocodingBusy(Exception):
    """Too many searches at the same moment; try again shortly."""


def _clean(place):
    """Keep only what the page needs from one Nominatim result, or None if it's unusable."""
    try:
        lat, lon = float(place["lat"]), float(place["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    if not in_service_area(lon, lat):
        return None
    return {
        "name": place.get("display_name", ""),
        "lat": round(lat, 6),
        "lon": round(lon, 6),
        "type": place.get("type", ""),
    }


def search(query):
    """Up to GEOCODE_RESULT_LIMIT places in Dublin matching the query, best match first."""
    query = " ".join(query.split())
    cache_key = "geocode:" + hashlib.sha256(query.casefold().encode()).hexdigest()
    results = cache.get(cache_key)
    if results is not None:
        return results

    min_lon, min_lat, max_lon, max_lat = settings.SERVICE_AREA_BBOX
    try:
        places = osm_http.polite_get(
            settings.NOMINATIM_URL,
            params={
                "q": query,
                "format": "jsonv2",
                "limit": settings.GEOCODE_RESULT_LIMIT,
                "countrycodes": "ie",
                "viewbox": f"{min_lon},{max_lat},{max_lon},{min_lat}",  # left, top, right, bottom
                "bounded": 1,  # only places inside the viewbox
            },
            rate_key=RATE_LIMIT_KEY,
            min_interval_s=settings.NOMINATIM_MIN_INTERVAL_S,
            timeout_s=settings.NOMINATIM_TIMEOUT_S,
        )
    except osm_http.ServiceBusy as error:
        raise GeocodingBusy from error
    except osm_http.ServiceError as error:
        raise GeocodingError(str(error)) from error

    if not isinstance(places, list):
        raise GeocodingError("Unexpected answer from Nominatim.")
    results = [place for place in map(_clean, places) if place is not None]
    cache.set(cache_key, results, settings.GEOCODE_CACHE_SECONDS)
    return results
