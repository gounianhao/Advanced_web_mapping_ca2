"""Shared validation rules."""

from django.conf import settings
from django.contrib.gis.geos import Point
from rest_framework import serializers


def in_service_area(lon, lat):
    """True if the longitude/latitude is inside the Greater Dublin area the app covers."""
    min_lon, min_lat, max_lon, max_lat = settings.SERVICE_AREA_BBOX
    return min_lon <= lon <= max_lon and min_lat <= lat <= max_lat


def clean_dublin_point(value):
    """
    A GeoJSON Point from the API as a 2D Point in SRID 4326, or a
    ValidationError if it isn't a point or is outside Greater Dublin.
    Used for friends' starting places and for live positions.
    """
    if value.geom_type != "Point" or value.empty:
        raise serializers.ValidationError(
            'Send a GeoJSON Point, e.g. {"type": "Point", "coordinates": [-6.26, 53.35]}.'
        )
    if value.srid is None:
        value.srid = 4326
    elif value.srid != 4326:
        value = value.transform(4326, clone=True)
    if not in_service_area(value.x, value.y):
        raise serializers.ValidationError(
            "This place is outside the Greater Dublin area that Meet Halfway covers. "
            "Coordinates go in [longitude, latitude] order."
        )
    return Point(value.x, value.y, srid=4326)  # drops any height value
