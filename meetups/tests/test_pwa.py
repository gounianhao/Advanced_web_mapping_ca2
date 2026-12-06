"""
Tests for the Progressive Web App parts: the manifest, the service worker and
the offline page.
"""

import pytest

pytestmark = pytest.mark.django_db


def test_manifest_makes_the_app_installable(client):
    response = client.get("/manifest.webmanifest")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/manifest+json")
    data = response.json()
    assert (data["start_url"], data["scope"], data["display"]) == ("/", "/", "standalone")
    assert {"192x192", "512x512"} <= {icon["sizes"] for icon in data["icons"]}
    assert any(icon.get("purpose") == "maskable" for icon in data["icons"])


def test_service_worker_is_served_from_the_root_and_never_cached(client):
    response = client.get("/sw.js")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/javascript")
    assert "no-cache" in response["Cache-Control"]
    assert "/offline/" in response.content.decode()


def test_service_worker_embeds_the_cache_version(client, settings):
    settings.PWA_CACHE_VERSION = "abc1234"
    assert 'CACHE_VERSION = "abc1234"' in client.get("/sw.js").content.decode()


def test_offline_page_needs_no_network(client):
    response = client.get("/offline/")
    assert response.status_code == 200
    assert "cdn.jsdelivr.net" not in response.content.decode()


def test_pages_tell_the_service_worker_who_is_logged_in(client, user):
    assert 'data-authenticated="false"' in client.get("/").content.decode()
    client.force_login(user)
    page = client.get("/").content.decode()
    assert 'data-authenticated="true"' in page
    assert 'rel="manifest"' in page and 'name="theme-color"' in page
