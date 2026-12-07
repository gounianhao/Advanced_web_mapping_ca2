"""
Page views (the "Controller" in MVC; Django calls this layer "views").

The templates in templates/ and meetups/templates/ are the "View" layer.
"""

import json

from django.conf import settings
from django.db import connection
from django.http import HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.templatetags.static import static
from django.urls import reverse
from django.views.generic import TemplateView

from .models import Friend, MeetupGroup, Venue


class MapView(TemplateView):
    """The main page: a full-screen map with the group sidebar."""

    template_name = "meetups/map.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        # Passed to the browser as JSON (see json_script in the template),
        # so the JavaScript never has settings or URLs hard-coded in it.
        context["map_config"] = {
            "center": list(settings.MAP_DEFAULT_CENTER),
            "zoom": settings.MAP_DEFAULT_ZOOM,
            "user": user.username if user.is_authenticated else None,
            "csrfToken": get_token(self.request),
            "urls": {
                "venues": reverse("api:venue-list"),
                "groups": reverse("api:group-list"),
                "friends": reverse("api:friend-list"),
                "geocode": reverse("api:geocode"),
            },
            "radius": {
                "min": MeetupGroup.MIN_RADIUS_M,
                "max": MeetupGroup.MAX_RADIUS_M,
                "default": MeetupGroup._meta.get_field("search_radius_m").default,
            },
            "maxFriends": MeetupGroup.MAX_FRIENDS,
            "arrivalRadius": MeetupGroup.ARRIVAL_RADIUS_M,
        }
        context["venue_categories"] = Venue.Category.choices
        return context


class LiveView(TemplateView):
    """
    A friend's private page for sharing their live location on the way to the
    destination. No login: the token in the link is the key (404 if unknown).
    """

    template_name = "meetups/live.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        friend = get_object_or_404(
            Friend.objects.select_related("group", "group__destination"), share_token=kwargs["token"],
        )
        group = friend.group
        target = group.destination.location if group.destination else group.meeting_point
        context["friend"] = friend
        context["live_config"] = {
            "apiUrl": reverse("api:live", args=[friend.share_token]),
            "center": [target.y, target.x] if target else list(settings.MAP_DEFAULT_CENTER),
            "zoom": 16 if target else settings.MAP_DEFAULT_ZOOM,
        }
        return context


def health(request):
    """Used by the Docker health checks: answers "ok" when Django and the database are working."""
    connection.ensure_connection()
    return HttpResponse("ok", content_type="text/plain")


# ---------------------------------------------------------------------------
# Progressive Web App
# ---------------------------------------------------------------------------

def manifest(request):
    """The web app manifest: lets phones and Chrome install Meet Halfway like an app."""
    data = {
        "id": "/",
        "name": "Meet Halfway",
        "short_name": "Meet Halfway",
        "description": "Meet Halfway finds a fair meeting point for a group of friends, with cafés nearby.",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#ffffff",
        "theme_color": "#212529",
        "icons": [
            {"src": static("icons/icon-192.png"), "sizes": "192x192", "type": "image/png"},
            {"src": static("icons/icon-512.png"), "sizes": "512x512", "type": "image/png"},
            {
                "src": static("icons/icon-maskable-512.png"),
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "maskable",
            },
        ],
        # Shown by Android and Chrome in the install dialog.
        "screenshots": [
            {
                "src": static("pwa/screenshot-wide.png"),
                "sizes": "1440x900",
                "type": "image/png",
                "form_factor": "wide",
                "label": "The map with a group, its meeting point and cafés nearby",
            },
            {
                "src": static("pwa/screenshot-narrow.png"),
                "sizes": "780x1328",
                "type": "image/png",
                "form_factor": "narrow",
                "label": "Meet Halfway on a phone",
            },
        ],
    }
    return JsonResponse(data, content_type="application/manifest+json", json_dumps_params={"ensure_ascii": False})


def service_worker(request):
    """
    The service worker script, served from the site root.

    A worker only controls pages at or below its own URL, so it can't live in
    /static/. Django adds two values in front of static/pwa/sw.js: the cache
    version (a new one on every deploy, so browsers drop the old files) and the
    offline page's URL.
    """
    prelude = (
        f"const CACHE_VERSION = {json.dumps(settings.PWA_CACHE_VERSION)};\n"
        f"const OFFLINE_URL = {json.dumps(reverse('pwa-offline'))};\n\n"
    )
    script = (settings.BASE_DIR / "static" / "pwa" / "sw.js").read_text(encoding="utf-8")
    response = HttpResponse(prelude + script, content_type="text/javascript")
    # Browsers must always ask for the newest worker, or a deploy would not reach them.
    response["Cache-Control"] = "no-cache"
    return response


class OfflineView(TemplateView):
    """Shown by the service worker when a page is not saved and there is no connection."""

    template_name = "offline.html"
