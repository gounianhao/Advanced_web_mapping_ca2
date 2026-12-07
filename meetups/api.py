"""
REST API views (controllers that return JSON instead of HTML pages).

Venues are public. Groups, friends and address search need a logged-in user,
and each user only ever sees their own groups (anyone else's give a 404).
A friend's private live link (/api/live/<token>/) needs no login: the token is the key.
Interactive documentation: /api/docs/
"""

from django.conf import settings
from django.db.models import Count
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, Throttled
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_gis.filters import InBBoxFilter

from .filters import VenueFilter
from .models import Friend, MeetupGroup, Venue
from .serializers import (
    FairVenueSearchSerializer,
    FriendSerializer,
    GeocodeQuerySerializer,
    GeocodeResponseSerializer,
    LivePositionSerializer,
    LiveShareSerializer,
    LiveStatusSerializer,
    MeetingResultSerializer,
    MeetupGroupDetailSerializer,
    MeetupGroupSerializer,
    RouteSerializer,
    TrackingSerializer,
    VenueSearchQuerySerializer,
    VenueSearchSerializer,
    VenueSerializer,
)
from .services import geocoding, meeting, routing, tracking

DEFAULT_CATEGORIES = [Venue.Category.CAFE.value]


class NotReady(APIException):
    """The group can't be used for this yet (400)."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Add at least two friends to find a meeting point."
    default_code = "not_ready"


class ServiceUnavailable(APIException):
    """An outside service (the address search or the routing service) didn't answer (503)."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "The address search isn't available right now. Try again later, or click the map instead."
    default_code = "service_unavailable"


ROUTE_RESPONSES = {
    200: RouteSerializer,
    400: OpenApiResponse(description="The group has no meeting point or destination yet."),
    429: OpenApiResponse(description="Too many route requests at the same moment."),
    503: OpenApiResponse(description="The routing service could not be reached."),
}


def walking_route_response(start, group):
    """The walking route from start to the group's destination (or meeting point) as a GeoJSON Feature."""
    target = routing.route_target(group)
    if target is None:
        raise NotReady("Add at least two friends or choose a place to meet first.")
    end, to = target
    try:
        route = routing.walking_route(start, end)
    except routing.RoutingBusy as error:
        raise Throttled(wait=1, detail="Too many route requests right now.") from error
    except routing.RoutingError as error:
        raise ServiceUnavailable("Walking routes aren't available right now.") from error
    return Response(RouteSerializer({"route": route, "to": to}).data)


# ---------------------------------------------------------------------------
# Venues
# ---------------------------------------------------------------------------
class VenueViewSet(viewsets.ReadOnlyModelViewSet):
    """
    OpenStreetMap cafés, restaurants and pubs as GeoJSON. Public, because it is
    open data, not user data.

    ?in_bbox=minLon,minLat,maxLon,maxLat  only venues inside a box
    ?category=cafe                        filter by type (repeat for several)
    ?name=...                             name contains (ignoring case)
    """

    queryset = Venue.objects.all()
    serializer_class = VenueSerializer
    permission_classes = [permissions.AllowAny]

    # in_bbox -> WHERE location @ <bbox polygon>, answered from the GiST index.
    filter_backends = [InBBoxFilter, DjangoFilterBackend]
    bbox_filter_field = "location"
    filterset_class = VenueFilter

    def list(self, request, *args, **kwargs):
        # No paging: the map needs every venue in view in one response.
        # VENUE_LIST_LIMIT caps the size if the whole area is requested.
        queryset = self.filter_queryset(self.get_queryset())[: settings.VENUE_LIST_LIMIT]
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)


# ---------------------------------------------------------------------------
# Groups
# ---------------------------------------------------------------------------
class MeetupGroupViewSet(viewsets.ModelViewSet):
    """
    The logged-in user's groups.

    The meeting point, hull and fairness score are worked out by PostGIS and
    kept up to date whenever a friend is added, moved or removed.
    """

    serializer_class = MeetupGroupSerializer

    def get_queryset(self):
        user = self.request.user
        if not user.is_authenticated:
            # Only reached while the API docs are generated; real requests
            # from anonymous users are refused before this point.
            return MeetupGroup.objects.none()
        queryset = (
            MeetupGroup.objects.filter(owner=user)
            .select_related("destination")
            .annotate(friend_count=Count("friends"))
        )
        if self.action != "list":
            queryset = queryset.prefetch_related("friends")
        return queryset

    def get_serializer_class(self):
        if self.action == "retrieve":
            return MeetupGroupDetailSerializer
        return MeetupGroupSerializer

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)

    def perform_update(self, serializer):
        old_destination = serializer.instance.destination_id
        group = serializer.save()
        if group.destination_id != old_destination:
            tracking.clear_arrivals(group)

    # --- helpers for the actions below --------------------------------------
    def _search_options(self, request, group):
        """Radius and categories from the query string, checked by VenueSearchQuerySerializer."""
        options = VenueSearchQuerySerializer(data=request.query_params)
        options.is_valid(raise_exception=True)
        radius = options.validated_data.get("radius", group.search_radius_m)
        categories = sorted(options.validated_data.get("category") or DEFAULT_CATEGORIES)
        return radius, categories

    @staticmethod
    def _require_meeting_point(group):
        if group.meeting_point is None:
            raise NotReady("This group has no meeting point yet. Add at least two friends first.")

    # --- actions --------------------------------------------------------------
    @extend_schema(
        request=None,
        parameters=[VenueSearchQuerySerializer],
        responses={200: MeetingResultSerializer, 400: OpenApiResponse(description="Fewer than two friends.")},
    )
    @action(detail=True, methods=["post"])
    def compute(self, request, pk=None):
        """
        Work out the meeting point, each friend's line and distance, the
        group's area and the fairness score, and list venues around the point.
        """
        group = self.get_object()
        radius, categories = self._search_options(request, group)
        try:
            area = meeting.compute_meeting(group)
        except meeting.NotEnoughFriends as error:
            raise NotReady(str(error)) from error

        group = self.get_object()  # reload with the saved results
        search = meeting.search_venues(group.meeting_point, radius, categories)
        result = {"group": group, "area": area, "venues": search}
        return Response(MeetingResultSerializer(result, context=self.get_serializer_context()).data)

    @extend_schema(
        parameters=[VenueSearchQuerySerializer],
        responses={200: VenueSearchSerializer, 400: OpenApiResponse(description="No meeting point yet, or a bad option.")},
    )
    @action(detail=True, methods=["get"])
    def venues(self, request, pk=None):
        """Venues within the radius of the meeting point, nearest first (the 5 nearest if none are in range)."""
        group = self.get_object()
        radius, categories = self._search_options(request, group)
        self._require_meeting_point(group)
        search = meeting.search_venues(group.meeting_point, radius, categories)
        return Response(VenueSearchSerializer(search, context=self.get_serializer_context()).data)

    @extend_schema(
        parameters=[VenueSearchQuerySerializer],
        responses={200: FairVenueSearchSerializer, 400: OpenApiResponse(description="No meeting point yet, or a bad option.")},
    )
    @action(detail=True, methods=["get"], url_path="fair-venues")
    def fair_venues(self, request, pk=None):
        """The same venues, ranked by how evenly the trip to each one is shared by the group."""
        group = self.get_object()
        radius, categories = self._search_options(request, group)
        self._require_meeting_point(group)
        search = meeting.search_fair_venues(group, radius, categories)
        return Response(FairVenueSearchSerializer(search, context=self.get_serializer_context()).data)

    @extend_schema(responses={200: TrackingSerializer})
    @action(detail=True, methods=["get"])
    def tracking(self, request, pk=None):
        """Where each friend who shares their location is now, and how far they have left to go."""
        group = self.get_object()
        friends = tracking.with_remaining_distance(group.friends.all())
        result = {
            "destination_venue": group.destination,
            "arrival_radius_m": MeetupGroup.ARRIVAL_RADIUS_M,
            "friends": friends,
        }
        return Response(TrackingSerializer(result, context=self.get_serializer_context()).data)


# ---------------------------------------------------------------------------
# Friends
# ---------------------------------------------------------------------------
class FriendViewSet(viewsets.ModelViewSet):
    """
    Friends in the logged-in user's groups. Use ?group=<id> for one group.

    Adding, moving or removing a friend updates the group's meeting point
    straight away.
    """

    serializer_class = FriendSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["group"]

    def get_queryset(self):
        user = self.request.user
        if not user.is_authenticated:
            return Friend.objects.none()  # only while the API docs are generated
        return Friend.objects.filter(group__owner=user).select_related("group", "group__destination")

    def perform_create(self, serializer):
        friend = serializer.save()
        self._refresh(friend)

    def perform_update(self, serializer):
        friend = serializer.save()
        if "location" in serializer.validated_data:
            self._refresh(friend)

    def perform_destroy(self, instance):
        group = instance.group
        instance.delete()
        meeting.refresh_meeting(group)

    @staticmethod
    def _refresh(friend):
        meeting.refresh_meeting(friend.group)
        # Show the new line and distance in the response.
        friend.refresh_from_db(fields=["line_to_meeting", "distance_m"])

    @extend_schema(responses=ROUTE_RESPONSES)
    @action(detail=True, methods=["get"])
    def route(self, request, pk=None):
        """The walking route from the friend's starting place to the destination (or the meeting point)."""
        friend = self.get_object()
        return walking_route_response(friend.location, friend.group)


# ---------------------------------------------------------------------------
# Live location sharing (a friend's private link)
# ---------------------------------------------------------------------------
class LiveShareThrottle(ScopedRateThrottle):
    """The "live" rate limit counted per link, so friends on the same Wi-Fi don't share one limit."""

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": view.kwargs["token"]}


class LiveShareView(APIView):
    """
    A friend's private link. Their phone reads the plan (GET), sends its
    position while they travel (PUT) and stops sharing (DELETE).

    No login: the random token in the URL is the key. Without session
    authentication there is also no CSRF check, so the link works the same
    in a browser where the group's owner happens to be logged in.
    """

    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    # The per-address limit for visitors, plus the per-link "live" limit.
    throttle_classes = [AnonRateThrottle, LiveShareThrottle]
    throttle_scope = "live"

    def get_friend(self, token):
        friends = Friend.objects.select_related("group", "group__destination")
        return get_object_or_404(tracking.with_remaining_distance(friends), share_token=token)

    @extend_schema(responses={200: LiveShareSerializer, 404: OpenApiResponse(description="Unknown or ended link.")})
    def get(self, request, token):
        """The friend's name, the group's meeting point and destination, and their live state."""
        return Response(LiveShareSerializer(self.get_friend(token)).data)

    @extend_schema(
        request=LivePositionSerializer,
        responses={
            200: LiveStatusSerializer,
            400: OpenApiResponse(description="Not a point, or outside Greater Dublin."),
            404: OpenApiResponse(description="Unknown or ended link."),
        },
    )
    def put(self, request, token):
        """Save the friend's current position and say whether they have arrived."""
        friend = self.get_friend(token)
        position = LivePositionSerializer(data=request.data)
        position.is_valid(raise_exception=True)
        status_now = tracking.record_position(
            friend, position.validated_data["location"], position.validated_data["accuracy_m"],
        )
        return Response(LiveStatusSerializer(status_now).data)

    @extend_schema(request=None, responses={204: None, 404: OpenApiResponse(description="Unknown or ended link.")})
    def delete(self, request, token):
        """Stop sharing: the live position is removed."""
        tracking.stop_sharing(self.get_friend(token))
        return Response(status=status.HTTP_204_NO_CONTENT)


class LiveRouteView(LiveShareView):
    """The walking route for a friend's private link: from where they are now, if they are sharing."""

    http_method_names = ["get", "head", "options"]

    @extend_schema(responses={**ROUTE_RESPONSES, 404: OpenApiResponse(description="Unknown or ended link.")})
    def get(self, request, token):
        """The walking route from the friend's live position (or starting place) to the destination."""
        friend = self.get_friend(token)
        return walking_route_response(friend.live_location or friend.location, friend.group)


# ---------------------------------------------------------------------------
# Address search
# ---------------------------------------------------------------------------
class GeocodeView(APIView):
    """
    Find an address or place in Greater Dublin with OpenStreetMap Nominatim.

    Results are cached and Nominatim is asked at most once per second.
    """

    throttle_scope = "geocode"  # its own per-user limit (see DEFAULT_THROTTLE_RATES)

    @extend_schema(
        parameters=[GeocodeQuerySerializer],
        responses={
            200: GeocodeResponseSerializer,
            429: OpenApiResponse(description="Too many searches at the same moment."),
            503: OpenApiResponse(description="Nominatim could not be reached."),
        },
    )
    def get(self, request):
        options = GeocodeQuerySerializer(data=request.query_params)
        options.is_valid(raise_exception=True)
        query = options.validated_data["q"]
        try:
            results = geocoding.search(query)
        except geocoding.GeocodingBusy as error:
            raise Throttled(wait=1, detail="Too many address searches right now.") from error
        except geocoding.GeocodingError as error:
            raise ServiceUnavailable() from error
        return Response({"query": query, "results": results})
