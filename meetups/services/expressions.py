"""
Query expressions for the PostGIS features GeoDjango has no ready-made name for.

They let spatial.py write every query as a normal Django QuerySet, while the
SQL that reaches PostGIS stays the same as hand-written SQL would be:

    AsGeography(expr)          (expr)::geography
    geography_value(point)     a point sent to PostgreSQL as geography
    geodesic_distance(a, b)    ST_Distance(a::geography, b::geography), in metres
    ConvexHull(expr)           ST_ConvexHull(expr)
    KnnDistance(a, b)          a <-> b, the nearest-neighbour operator
"""

from django.contrib.gis.db.models import GeometryField
from django.contrib.gis.db.models.functions import Distance, GeoFunc
from django.contrib.gis.geos import GEOSGeometry
from django.db.models import FloatField, Func, Value
from django.db.models.functions import Cast

# All geometry in the app is WGS 84 longitude/latitude.
WGS84 = 4326


class AsGeography(Func):
    """
    expression::geography, so PostGIS measures on the curved Earth in metres.

    The SQL is the same expression as the venue index from migration 0002,
    (location::geography), so PostgreSQL can answer the query from that index.
    """

    arity = 1
    template = "(%(expressions)s)::geography"
    output_field = GeometryField(srid=WGS84, geography=True)


def geography_value(point):
    """A fixed point (a GEOS Point in SRID 4326) sent to PostgreSQL as geography."""
    return Value(point, output_field=GeometryField(srid=WGS84, geography=True))


def _as_geography(value):
    """A field name or expression becomes (value)::geography; a GEOS point becomes a geography value."""
    if isinstance(value, GEOSGeometry):
        return geography_value(value)
    return AsGeography(value)


def geodesic_distance(lhs, rhs):
    """
    ST_Distance between two geographies: the distance in metres on the curved
    Earth, as a float. Each side can be a field name, an expression or a GEOS Point.
    """
    return Cast(Distance(_as_geography(lhs), _as_geography(rhs)), FloatField())


class ConvexHull(GeoFunc):
    """
    ST_ConvexHull: the smallest shape without dents that holds every point.

    The result is a point, a line or a polygon depending on the points, so the
    output is a plain GeometryField and GeoDjango returns the matching class.
    """

    function = "ST_ConvexHull"
    arity = 1
    output_field = GeometryField(srid=WGS84)


class KnnDistance(Func):
    """
    lhs <-> rhs, the PostGIS nearest-neighbour (KNN) operator.

    Used in order_by(): the GiST index then returns rows nearest first, so
    PostgreSQL reads only as many rows as the LIMIT asks for.
    """

    arity = 2
    arg_joiner = " <-> "
    template = "%(expressions)s"
    output_field = FloatField()
