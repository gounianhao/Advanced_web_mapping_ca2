"""Walking routes from each friend to the destination (or the meeting point), via OSRM."""

import pytest
import requests
from rest_framework.test import APIClient

from meetups.models import Friend
from meetups.services import meeting

from .helpers import CENTRE, shifted

pytestmark = pytest.mark.django_db

DESTINATION = shifted(CENTRE, east_m=500)


class FakeOSRM:
    """Stands in for requests.get so the tests never call the real routing service."""

    def __init__(self, error=None, distance=1234.0, duration=900.0):
        self.error = error
        self.distance = distance
        self.duration = duration
        self.calls = []

    def __call__(self, url, params=None, headers=None, timeout=None):
        self.calls.append({"url": url, "params": params, "headers": headers})
        if self.error:
            raise self.error
        self.start, self.end = self.points(len(self.calls) - 1)
        return self

    def points(self, call):
        """The start and end the app asked for, as (lon, lat) pairs, from {url}/{lon},{lat};{lon},{lat}."""
        pairs = self.calls[call]["url"].rsplit("/", 1)[1].split(";")
        return [tuple(float(n) for n in pair.split(",")) for pair in pairs]

    def raise_for_status(self):
        pass

    def json(self):
        middle = ((self.start[0] + self.end[0]) / 2, self.start[1] + 0.001)
        return {
            "code": "Ok",
            "routes": [{
                "geometry": {"type": "LineString", "coordinates": [list(self.start), list(middle), list(self.end)]},
                "distance": self.distance,
                "duration": self.duration,
            }],
        }


@pytest.fixture
def osrm(monkeypatch):
    fake = FakeOSRM()
    monkeypatch.setattr("meetups.services.osm_http.requests.get", fake)
    return fake


@pytest.fixture
def group(make_group):
    """Two friends 2 km apart with their meeting point worked out, and no destination yet."""
    group = make_group(shifted(CENTRE, east_m=-1000), shifted(CENTRE, east_m=1000))
    meeting.compute_meeting(group)
    group.refresh_from_db()
    return group


@pytest.fixture
def with_destination(api, group, make_venue):
    venue = make_venue(DESTINATION, name="Bewley's")
    assert api.patch(f"/api/groups/{group.pk}/", {"destination": venue.pk}).status_code == 200
    group.refresh_from_db()
    return group


def route_url(friend):
    return f"/api/friends/{friend.pk}/route/"


def close_to(pair, point):
    return abs(pair[0] - point.x) < 1e-5 and abs(pair[1] - point.y) < 1e-5


def test_route_goes_from_the_friend_to_the_destination(api, with_destination, osrm):
    friend = with_destination.friends.first()
    response = api.get(route_url(friend))

    assert response.status_code == 200
    data = response.json()
    assert data["type"] == "Feature"
    assert data["geometry"]["type"] == "LineString"
    assert len(data["geometry"]["coordinates"]) == 3
    assert data["properties"] == {"distance_m": 1234.0, "duration_s": 900.0, "to": "destination"}
    start, end = osrm.points(0)
    assert close_to(start, friend.location)  # OSRM wants lon,lat with the start first
    assert close_to(end, DESTINATION)
    assert "MeetHalfway" in osrm.calls[0]["headers"]["User-Agent"]


def test_route_falls_back_to_the_meeting_point(api, group, osrm):
    friend = group.friends.first()
    response = api.get(route_url(friend))

    assert response.status_code == 200
    assert response.json()["properties"]["to"] == "meeting_point"
    assert close_to(osrm.points(0)[1], group.meeting_point)


def test_routes_are_cached(api, with_destination, osrm):
    friend = with_destination.friends.first()
    assert api.get(route_url(friend)).status_code == 200
    assert api.get(route_url(friend)).status_code == 200
    assert len(osrm.calls) == 1


def test_route_reports_when_the_routing_service_is_down(api, with_destination, monkeypatch):
    monkeypatch.setattr("meetups.services.osm_http.requests.get", FakeOSRM(error=requests.Timeout("too slow")))
    response = api.get(route_url(with_destination.friends.first()))
    assert response.status_code == 503
    assert response.json()["detail"]


def test_route_needs_a_meeting_point_or_destination(api, make_group, osrm):
    lonely = make_group(CENTRE)
    response = api.get(route_url(lonely.friends.first()))
    assert response.status_code == 400
    assert osrm.calls == []


def test_friend_link_route_starts_from_the_live_position(with_destination, osrm):
    friend = with_destination.friends.first()
    on_the_way = shifted(CENTRE, north_m=200)
    Friend.objects.filter(pk=friend.pk).update(live_location=on_the_way)

    response = APIClient().get(f"/api/live/{friend.share_token}/route/")  # no login

    assert response.status_code == 200
    assert response.json()["properties"]["to"] == "destination"
    assert close_to(osrm.points(0)[0], on_the_way)


def test_other_users_cannot_route_my_friends(group, other_user, osrm):
    stranger = APIClient()
    stranger.force_authenticate(user=other_user)
    assert stranger.get(route_url(group.friends.first())).status_code == 404
    assert osrm.calls == []


def test_a_routing_error_code_is_a_service_error(api, with_destination, monkeypatch):
    class NoRoute(FakeOSRM):
        def json(self):
            return {"code": "NoRoute", "message": "Impossible route between points"}

    monkeypatch.setattr("meetups.services.osm_http.requests.get", NoRoute())
    assert api.get(route_url(with_destination.friends.first())).status_code == 503


def test_unknown_link_has_no_route(osrm):
    assert APIClient().get("/api/live/00000000-0000-4000-8000-000000000000/route/").status_code == 404
