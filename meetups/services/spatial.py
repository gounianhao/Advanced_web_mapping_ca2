"""
Spatial queries, written as GeoDjango QuerySets.

Everything is stored in WGS 84 (SRID 4326, longitude/latitude in degrees).
Two techniques keep the maths in metres:

* Shapes (the centroid and the search circle) are worked out in Irish
  Transverse Mercator (ITM, SRID 2157), a flat projection in metres made for
  Ireland, and then transformed back to 4326 for Leaflet.
* Distances use the geography type (AsGeography in expressions.py), which
  measures on the curved Earth and returns metres. The venue table has a GiST
  index on location::geography (migration 0002), so venue searches use it.

Function                 GeoDjango                                  PostGIS it runs
meeting_point            Transform(Centroid(Collect(...)))          ST_Transform, ST_Centroid, ST_Collect
lines_to_point           geodesic_distance + GEOS LineString        ST_Distance on geography
group_hull               ConvexHull(Collect(...)), Area             ST_ConvexHull, ST_Area
search_area              GEOS buffer in ITM                         (GEOS, the engine behind ST_Buffer)
venue_search_queryset    filter(geog__dwithin=...)                  ST_DWithin with the geography index
nearest_venues           order_by(KnnDistance(...))                 <-> nearest neighbour, using the index
rank_by_fairness         Subquery with Avg, Max and StdDev          ST_Distance, avg, max, stddev_pop
venues_in_hull           filter(location__within=hull)              ST_Within with the GiST index
"""

from django.contrib.gis.db.models import Collect
from django.contrib.gis.db.models.functions import Area, Centroid, Transform
from django.contrib.gis.geos import LineString
from django.contrib.gis.measure import D
from django.db.models import Avg, Count, F, Max, OuterRef, StdDev, Subquery, Value
from django.db.models.functions import Coalesce, Greatest, Least, NullIf

from ..models import Friend, MeetupGroup, Venue
from .expressions import WGS84, AsGeography, ConvexHull, KnnDistance, geodesic_distance, geography_value

# Irish Transverse Mercator: a flat projection in metres made for Ireland.
ITM = 2157


def _friends(group_id):
    return Friend.objects.filter(group_id=group_id)


# ---------------------------------------------------------------------------
# The group: meeting point, lines and area
# ---------------------------------------------------------------------------
def meeting_point(group_id):
    """The centroid of all the friends in a group, or None if it has no friends."""
    result = _friends(group_id).aggregate(
        # All friends as one MultiPoint in metres (ITM), its centre, back to lon/lat.
        point=Transform(Centroid(Collect(Transform("location", ITM))), WGS84),
    )
    return result["point"]


def lines_to_point(group_id, point):
    """A straight line from each friend to the point and its length: {friend_id: (line, metres)}."""
    friends = _friends(group_id).annotate(metres=geodesic_distance("location", point))
    return {
        friend.pk: (LineString(friend.location, point, srid=WGS84), friend.metres)
        for friend in friends
    }


def group_hull(group_id):
    """
    The convex hull of the friends (the smallest shape without dents that
    holds them all) and its area in square metres.

    With three or more friends that are not in a straight line the hull is a
    polygon. With one friend it is a point, and with two friends (or friends
    in a line) it is a line. Those have no area, so (None, 0.0) is returned.
    """
    result = _friends(group_id).aggregate(
        hull=ConvexHull(Collect("location")),
        # Area on geography is in square metres.
        area=Area(AsGeography(ConvexHull(Collect("location")))),
    )
    hull = result["hull"]
    if hull is None or hull.geom_type != "Polygon":
        return None, 0.0
    return hull, result["area"].sq_m


def search_area(point, radius_m):
    """A circle of radius_m metres around the point, as a polygon to draw on the map."""
    # Buffer in ITM, where the radius is in metres. 16 segments per quarter
    # circle (64 sides) is smooth enough to look round.
    circle = point.transform(ITM, clone=True).buffer(radius_m, quadsegs=16)
    circle.transform(WGS84)
    return circle


# ---------------------------------------------------------------------------
# Venues around the meeting point
# ---------------------------------------------------------------------------
def venue_search_queryset(point, radius_m, categories):
    """
    Venues of the given categories within radius_m of the point, nearest
    first, each with .distance_m. Not sliced, so "manage.py
    explain_venue_search" can show the plan of this exact query.
    """
    return (
        Venue.objects.filter(category__in=list(categories))
        # True distance in metres, answered from the GiST index on location::geography.
        .alias(geog=AsGeography("location"))
        .filter(geog__dwithin=(point, D(m=radius_m)))
        .annotate(distance_m=geodesic_distance("location", point))
        .order_by("distance_m", "name")
    )


def venues_within(point, radius_m, categories, limit):
    """Venues of the given categories within radius_m of the point, nearest first, each with .distance_m."""
    return list(venue_search_queryset(point, radius_m, categories)[:limit])


def nearest_venues(point, categories, count):
    """The `count` venues closest to the point, however far away they are, each with .distance_m."""
    venues = list(
        Venue.objects.filter(category__in=list(categories))
        .annotate(distance_m=geodesic_distance("location", point))
        # The GiST index returns venues in order of distance, so only the
        # first few rows are read.
        .order_by(KnnDistance(AsGeography("location"), geography_value(point)))[:count]
    )
    # <-> on geography measures on a sphere and ST_Distance on the spheroid, so
    # sort again by the exact distance that is shown to the user.
    return sorted(venues, key=lambda venue: venue.distance_m)


def rank_by_fairness(group_id, point, venue_ids):
    """
    The given venues ranked by how fair each one is for the whole group.

    For every venue the distance from each friend is measured. A venue where
    everyone travels about the same distance gets a high score (same formula
    as fairness.fairness_score). Each venue gets .distance_m (from the
    meeting point), .mean_trip_m, .longest_trip_m and .fairness_score.
    """
    if not venue_ids:
        return []

    # Every friend's straight-line trip to the venue of the outer query,
    # grouped so each statistic below is a single value per venue.
    trips = (
        _friends(group_id)
        .annotate(metres=geodesic_distance("location", OuterRef("location")))
        .values("group_id")
        .order_by()
    )

    def trip_statistic(aggregate):
        return Subquery(trips.annotate(value=aggregate).values("value"))

    venues = (
        Venue.objects.filter(pk__in=list(venue_ids))
        .annotate(
            distance_m=geodesic_distance("location", point),
            mean_trip_m=trip_statistic(Avg("metres")),
            longest_trip_m=trip_statistic(Max("metres")),
        )
        .alias(spread_m=trip_statistic(StdDev("metres", sample=False)))
        # 100 x (1 - spread / mean), kept between 0 and 100. A mean of 0 means
        # everyone is already there, which is perfectly fair.
        .annotate(
            fairness_score=Coalesce(
                Greatest(
                    Value(0.0),
                    Least(Value(100.0), 100.0 * (1.0 - F("spread_m") / NullIf(F("mean_trip_m"), 0.0))),
                ),
                Value(100.0),
            ),
        )
        .order_by("-fairness_score", "longest_trip_m", "name")
    )
    venues = list(venues)
    for venue in venues:
        venue.fairness_score = round(venue.fairness_score, 1)
    return venues


def venues_in_hull(group_id):
    """How many venues of each category are inside the group's saved hull: {"cafe": 12, ...}."""
    counts = dict.fromkeys(Venue.Category.values, 0)
    hull = MeetupGroup.objects.filter(pk=group_id).values_list("hull", flat=True).first()
    if hull is None:
        return counts
    inside = (
        Venue.objects.filter(location__within=hull)   # uses the GiST index on the venue locations
        .order_by()
        .values("category")
        .annotate(count=Count("pk"))
        .values_list("category", "count")
    )
    counts.update(inside)
    return counts
