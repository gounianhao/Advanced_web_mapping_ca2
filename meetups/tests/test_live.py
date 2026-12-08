"""Choosing a destination, sharing a live location and the arrival geofence."""

import uuid

import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from meetups.models import Friend
from meetups.services import meeting

from .helpers import CENTRE, geojson, metres_between, shifted

pytestmark = pytest.mark.django_db

# Where the group has chosen to meet: a café 500 m east of the centre.
DESTINATION = shifted(CENTRE, east_m=500)


@pytest.fixture
def setup(api, make_group, make_venue):
    """A group of two whose destination is a café 500 m east of CENTRE: (group, venue, friend)."""
    group = make_group(shifted(CENTRE, east_m=-1000), shifted(CENTRE, east_m=1000))
    meeting.compute_meeting(group)
    venue = make_venue(DESTINATION, name="Bewley's")
    assert api.patch(f"/api/groups/{group.pk}/", {"destination": venue.pk}).status_code == 200
    group.refresh_from_db()
    return group, venue, group.friends.first()


def live_url(friend):
    return f"/api/live/{friend.share_token}/"


def send_position(friend, point, accuracy_m=10, client=None):
    client = client or APIClient()
    return client.put(live_url(friend), {"location": geojson(point), "accuracy_m": accuracy_m})


# --- the owner's side -------------------------------------------------------------
def test_owner_chooses_a_destination(api, make_group, make_venue):
    group = make_group(shifted(CENTRE, east_m=-1000), shifted(CENTRE, east_m=1000))
    venue = make_venue(DESTINATION, name="Bewley's")
    assert api.patch(f"/api/groups/{group.pk}/", {"destination": venue.pk}).status_code == 200
    data = api.get(f"/api/groups/{group.pk}/").json()
    assert data["destination_venue"]["properties"]["name"] == venue.name


def test_changing_the_destination_clears_arrivals(api, setup, make_venue):
    group, _, friend = setup
    Friend.objects.filter(pk=friend.pk).update(arrived_at=timezone.now())
    other = make_venue(shifted(CENTRE, north_m=300), name="Another café")
    assert api.patch(f"/api/groups/{group.pk}/", {"destination": other.pk}).status_code == 200
    friend.refresh_from_db()
    assert friend.arrived_at is None


def test_friends_show_a_share_link(api, setup):
    _, _, friend = setup
    share_url = api.get(f"/api/friends/{friend.pk}/").json()["share_url"]
    assert share_url.endswith(f"/live/{friend.share_token}/")


def test_tracking_is_only_for_the_owner(api, setup, other_user):
    group, _, _ = setup
    response = api.get(f"/api/groups/{group.pk}/tracking/")
    assert response.status_code == 200
    assert all("remaining_m" in friend for friend in response.json()["friends"])

    stranger = APIClient()
    stranger.force_authenticate(user=other_user)
    assert stranger.get(f"/api/groups/{group.pk}/tracking/").status_code == 404


# --- the friend's side: the private link ---------------------------------------------
def test_live_position_is_saved_without_logging_in(setup):
    _, _, friend = setup
    response = send_position(friend, CENTRE)
    assert response.status_code == 200
    assert response.json()["arrived"] is False
    assert response.json()["remaining_m"] == pytest.approx(500, abs=5)
    friend.refresh_from_db()
    assert friend.live_location is not None


def test_sharing_moves_the_friend_and_the_meeting_point(setup):
    # The friends start 1 km west and 1 km east of CENTRE. The western one
    # shares from CENTRE, so the middle moves to 500 m east of it.
    group, _, friend = setup
    assert send_position(friend, CENTRE).status_code == 200

    friend.refresh_from_db()
    group.refresh_from_db()
    assert metres_between(friend.location, CENTRE) < 1
    assert friend.place_name == "Live location"
    assert friend.distance_m == pytest.approx(500, abs=5)
    assert metres_between(group.meeting_point, shifted(CENTRE, east_m=500)) < 5


def test_rough_fix_does_not_move_the_friend(setup):
    group, _, friend = setup
    start, meeting_point = friend.location, group.meeting_point
    assert send_position(friend, CENTRE, accuracy_m=800).status_code == 200

    friend.refresh_from_db()
    group.refresh_from_db()
    assert friend.live_location is not None
    assert friend.location.equals_exact(start, 1e-9)
    assert group.meeting_point.equals_exact(meeting_point, 1e-9)


def test_owner_sees_where_each_friend_is_now(api, setup):
    group, _, friend = setup
    assert send_position(friend, CENTRE).status_code == 200
    data = api.get(f"/api/groups/{group.pk}/tracking/").json()
    tracked = next(f for f in data["friends"] if f["id"] == friend.pk)
    assert tracked["location"]["coordinates"] == pytest.approx([CENTRE.x, CENTRE.y], abs=1e-5)


def test_arrival_is_detected_within_75_m_and_stays(setup):
    _, _, friend = setup
    first = send_position(friend, shifted(DESTINATION, east_m=50)).json()
    assert first["arrived"] is True
    assert first["arrived_at"] is not None

    # Walking a bit further away afterwards doesn't undo the arrival.
    later = send_position(friend, shifted(DESTINATION, east_m=120)).json()
    assert later["arrived"] is True
    assert later["arrived_at"] == first["arrived_at"]


def test_inaccurate_fix_does_not_count_as_arrival(setup):
    _, _, friend = setup
    response = send_position(friend, shifted(DESTINATION, north_m=20), accuracy_m=150)
    assert response.json()["arrived"] is False


def test_live_position_outside_dublin_is_rejected(setup):
    _, _, friend = setup
    cork = {"type": "Point", "coordinates": [-8.47, 51.90]}
    response = APIClient().put(live_url(friend), {"location": cork, "accuracy_m": 10})
    assert response.status_code == 400


def test_unknown_link_is_404(client):
    assert APIClient().get(f"/api/live/{uuid.uuid4()}/").status_code == 404
    assert client.get(f"/live/{uuid.uuid4()}/").status_code == 404


def test_link_stops_working_when_the_friend_is_removed(api, setup):
    _, _, friend = setup
    assert api.delete(f"/api/friends/{friend.pk}/").status_code == 204
    assert APIClient().get(live_url(friend)).status_code == 404


def test_stop_sharing_clears_the_live_position(setup):
    _, _, friend = setup
    assert send_position(friend, CENTRE).status_code == 200
    assert APIClient().delete(live_url(friend)).status_code == 204
    friend.refresh_from_db()
    assert friend.live_location is None
    assert metres_between(friend.location, CENTRE) < 1  # stays where they last shared from


def test_live_link_works_in_a_browser_that_is_logged_in(setup, user):
    _, _, friend = setup
    browser = APIClient(enforce_csrf_checks=True)
    browser.force_login(user)
    assert send_position(friend, CENTRE, client=browser).status_code == 200


def test_live_endpoint_has_its_own_rate_limit(setup, monkeypatch):
    _, _, friend = setup
    monkeypatch.setitem(ScopedRateThrottle.THROTTLE_RATES, "live", "2/min")
    phone = APIClient()
    assert send_position(friend, CENTRE, client=phone).status_code == 200
    assert send_position(friend, CENTRE, client=phone).status_code == 200
    assert send_position(friend, CENTRE, client=phone).status_code == 429
