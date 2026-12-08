"""
Live location sharing and the arrival geofence.

A friend opens their private link (/live/<token>/) and shares their position.
While they share, their point on the map is where their phone is: each fix
accurate to MOVE_ACCURACY_M moves the friend there and the meeting point is
worked out again, so the group is planned from where people really are.

Once the owner has chosen a destination, each position is also measured
against it on geography, in metres. Within ARRIVAL_RADIUS_M (75 m), with a GPS
fix at least that accurate, the friend is marked as arrived. The arrival
stays even if they walk off again; only a new destination resets it.
"""

from dataclasses import dataclass
from datetime import datetime

from django.contrib.gis.measure import D
from django.db.models import BooleanField, ExpressionWrapper, Q
from django.utils import timezone

from ..models import Friend, MeetupGroup
from . import meeting
from .expressions import AsGeography, geodesic_distance

# A fix less accurate than this (e.g. from a phone mast) only updates the live
# dot: it doesn't move the friend or the meeting point.
MOVE_ACCURACY_M = 500
# Moves smaller than this (about 10 m, in degrees) don't recalculate the
# meeting point, so a phone standing still doesn't redo the work every few seconds.
MOVE_TOLERANCE_DEG = 0.0001
LIVE_PLACE_NAME = "Live location"


@dataclass(frozen=True)
class LiveStatus:
    """What the friend's phone is told after each position it sends."""

    remaining_m: float | None   # straight-line distance to the destination
    arrived: bool
    arrived_at: datetime | None


def record_position(friend, point, accuracy_m):
    """Save the friend's live position, move them there, and check it against the destination."""
    now = timezone.now()
    friend.live_location = point
    friend.live_updated_at = now
    fields = ["live_location", "live_updated_at"]

    moved = accuracy_m <= MOVE_ACCURACY_M and not friend.location.equals_exact(point, MOVE_TOLERANCE_DEG)
    if moved:
        friend.location = point
        friend.place_name = LIVE_PLACE_NAME
        fields += ["location", "place_name"]
    friend.save(update_fields=fields)
    if moved:
        meeting.refresh_meeting(friend.group)

    destination = friend.group.destination
    if destination is None:
        return LiveStatus(None, False, None)

    # One query: the distance in metres, and whether the position is inside
    # the circle (ST_DWithin on geography).
    check = (
        Friend.objects.filter(pk=friend.pk)
        .alias(live=AsGeography("live_location"))
        .annotate(
            remaining_m=geodesic_distance("live_location", destination.location),
            inside=ExpressionWrapper(
                Q(live__dwithin=(destination.location, D(m=MeetupGroup.ARRIVAL_RADIUS_M))),
                output_field=BooleanField(),
            ),
        )
        .values("remaining_m", "inside")
        .get()
    )

    # A fix less accurate than the circle could be anywhere in it, so it can't
    # count as arriving. The filter on arrived_at makes the first arrival the
    # one that is kept, even if two positions arrive at the same moment.
    if check["inside"] and accuracy_m <= MeetupGroup.ARRIVAL_RADIUS_M:
        Friend.objects.filter(pk=friend.pk, arrived_at__isnull=True).update(arrived_at=now)
    friend.refresh_from_db(fields=["arrived_at"])
    return LiveStatus(check["remaining_m"], friend.arrived_at is not None, friend.arrived_at)


def stop_sharing(friend):
    """Forget the friend's live position. They stay where they last shared from; an arrival is kept."""
    friend.live_location = None
    friend.live_updated_at = None
    friend.save(update_fields=["live_location", "live_updated_at"])


def clear_arrivals(group):
    """Called when the destination changes: nobody has arrived at the new place yet."""
    group.friends.update(arrived_at=None)


def with_remaining_distance(queryset):
    """Friends with .remaining_m, their live distance to the group's destination (None if unknown)."""
    return queryset.annotate(
        remaining_m=geodesic_distance("live_location", "group__destination__location"),
    )
