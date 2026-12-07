"""URL routes for the Meet Halfway pages."""

from django.urls import path

from . import views

app_name = "meetups"

urlpatterns = [
    path("", views.MapView.as_view(), name="map"),
    # A friend's private link for sharing their live location.
    path("live/<uuid:token>/", views.LiveView.as_view(), name="live"),
]
