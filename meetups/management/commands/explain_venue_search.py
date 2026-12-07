"""
Show how PostgreSQL runs the "venues within the radius" search.

    docker compose exec web python manage.py explain_venue_search

Runs EXPLAIN ANALYZE on the same QuerySet the API uses
(spatial.venue_search_queryset, with the API's VENUE_SEARCH_LIMIT).
A line such as "Index Scan using meetups_venue_location_geog_idx" (or a
"Bitmap Index Scan" on it) shows that the GiST index on location::geography
is used instead of reading every venue.
"""

from django.conf import settings
from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand

from meetups.models import Venue
from meetups.services import spatial


class Command(BaseCommand):
    help = "Print the query plan (EXPLAIN ANALYZE) of the venue radius search."

    def add_arguments(self, parser):
        # Default: the Spire on O'Connell Street.
        parser.add_argument("--lat", type=float, default=53.3498)
        parser.add_argument("--lon", type=float, default=-6.2603)
        parser.add_argument("--radius", type=int, default=300, help="Radius in metres.")
        parser.add_argument("--category", default=Venue.Category.CAFE.value,
                            choices=Venue.Category.values)

    def handle(self, *args, **options):
        point = Point(options["lon"], options["lat"], srid=4326)
        venues = spatial.venue_search_queryset(point, options["radius"], [options["category"]])
        self.stdout.write(venues[: settings.VENUE_SEARCH_LIMIT].explain(analyze=True, buffers=True))
