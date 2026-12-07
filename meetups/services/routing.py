"""
Walking routes with OSRM (the Open Source Routing Machine).

The app asks the FOSSGIS OSRM server (routing.openstreetmap.de, walking
profile) for the route along the streets from a friend to the group's
destination, or to the meeting point while no destination is chosen.
Requests go through osm_http (User-Agent, one request per second for the
whole app) and each route is cached for a day, so drawing the same group
again doesn't ask the server again.
"""

from dataclasses import dataclass

from django.conf import settings
from django.contrib.gis.geos import LineString
from django.core.cache import cache

from . import osm_http

RATE_LIMIT_KEY = "routing:last-request"


class RoutingError(Exception):
    """The routing service could not be reached or found no route."""


class RoutingBusy(Exception):
    """Too many route requests at the same moment; try again shortly."""


@dataclass(frozen=True)
class Route:
    line: LineString  # WGS 84, along the streets
    distance_m: float
    duration_s: float


def _rounded(point):
    """lon,lat rounded to 5 decimals (about a metre): the request and the cache key."""
    return f"{point.x:.5f},{point.y:.5f}"


def walking_route(start, end):
    """The walking route from start to end (Points in WGS 84)."""
    coordinates = f"{_rounded(start)};{_rounded(end)}"
    cache_key = f"route:foot:{coordinates}"
    cached = cache.get(cache_key)
    if cached is None:
        cached = _ask_osrm(coordinates)
        cache.set(cache_key, cached, settings.ROUTING_CACHE_SECONDS)
    return Route(
        line=LineString(cached["coordinates"], srid=4326),
        distance_m=cached["distance_m"],
        duration_s=cached["duration_s"],
    )


def _ask_osrm(coordinates):
    try:
        answer = osm_http.polite_get(
            f"{settings.ROUTING_URL}/{coordinates}",
            params={"overview": "full", "geometries": "geojson"},
            rate_key=RATE_LIMIT_KEY,
            min_interval_s=settings.ROUTING_MIN_INTERVAL_S,
            timeout_s=settings.ROUTING_TIMEOUT_S,
        )
    except osm_http.ServiceBusy as error:
        raise RoutingBusy from error
    except osm_http.ServiceError as error:
        raise RoutingError(str(error)) from error

    if not isinstance(answer, dict) or answer.get("code") != "Ok":
        message = answer.get("message", "no route") if isinstance(answer, dict) else "unexpected answer"
        raise RoutingError(message)
    try:
        route = answer["routes"][0]
        coordinates = [(float(lon), float(lat)) for lon, lat in route["geometry"]["coordinates"]]
        distance_m, duration_s = float(route["distance"]), float(route["duration"])
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise RoutingError("Unexpected answer from the routing service.") from error
    if not coordinates:
        raise RoutingError("The routing service sent an empty route.")
    if len(coordinates) == 1:
        coordinates.append(coordinates[0])  # start and end in the same place: still a valid line
    return {"coordinates": coordinates, "distance_m": round(distance_m, 1), "duration_s": round(duration_s, 1)}


def route_target(group):
    """Where friends walk to: (point, "destination") or (point, "meeting_point"), or None."""
    if group.destination is not None:
        return group.destination.location, "destination"
    if group.meeting_point is not None:
        return group.meeting_point, "meeting_point"
    return None
