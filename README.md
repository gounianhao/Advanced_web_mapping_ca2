# Meet Halfway

Friends enter where they are and get a fair meeting point with cafés nearby, then walk there
while the group watches them arrive.

- **Live site:** https://meethalfway-ca2.swedencentral.cloudapp.azure.com
- **Android app:** [app-debug.apk](https://github.com/gounianhao/Advanced_web_mapping_ca2/releases/latest/download/app-debug.apk) (latest release)
- **Demo login:** `demo` / `meethalfway-demo`
- **API docs:** https://meethalfway-ca2.swedencentral.cloudapp.azure.com/api/docs/

A location-based web app built with Django, PostGIS and Leaflet. It finds the middle point of a
group of friends, shows each person's line to it and the area the group covers, lists cafés
within 300 m and gives a fairness score based on how evenly the distances are spread. Once the
group picks a place, each friend gets a walking route and a private link that shares their
position until PostGIS sees them within 75 m of it.

![Map with a group of four friends, their meeting point and cafés nearby](docs/screenshots/map.png)

## What's new in CA2

- **Deployed in the cloud with HTTPS:** an Azure virtual machine runs the same Docker Compose stack
  behind Caddy, which gets a free Let's Encrypt certificate. GitHub Actions runs the tests on every push.
- **Installable and offline:** a web app manifest and a service worker make the site an installable
  PWA. The last group, its venues and the map tiles already seen still open without a connection.
- **Android app:** an Apache Cordova app around the live site, built into an APK by GitHub Actions.
- **Live location sharing:** the owner chooses a place; each friend opens a private link that
  sends their phone's position. A 75 m geofence (`ST_DWithin` on geography) marks who has arrived.
- **Walking routes:** each friend's route along the streets from OSRM (OpenStreetMap routing), with
  the walking time.
- **Spatial queries as GeoDjango QuerySets:** the raw SQL from CA1 is gone (see below).
- **Front end as ES modules:** `static/js/` is split into small modules (`core/`, `map/`, `planner/`, `pages/`).
- **A smaller image:** the web image only installs the GDAL and GEOS run time libraries.

## Tech stack

- **Database:** PostgreSQL 16 + PostGIS 3.4, managed with pgAdmin 4
- **Back end:** Python 3.12, Django 5.2 (GeoDjango), Django REST framework, drf-spectacular
- **Front end:** Bootstrap 5.3, Leaflet 1.9.4, Leaflet.markercluster, OpenStreetMap
- **Deployment:** Docker Compose with Caddy 2 (HTTPS), Nginx and gunicorn on a private network,
  on an Azure virtual machine (Ubuntu 24.04)
- **Mobile:** installable PWA (service worker) and an Android app with Apache Cordova 13 (cordova-android 15)
- **Routing:** OSRM on the FOSSGIS server (walking profile)
- **CI:** GitHub Actions (tests on every push, APK builds)

## Running it

Docker Desktop is required.

```bash
cp .env.example .env            # then set your own passwords and a long random DJANGO_SECRET_KEY
docker compose up --build -d
```

When the web container starts it applies the migrations, collects the static files and loads the
OpenStreetMap venues, so the app is ready after a minute (`docker compose ps` shows it as healthy).

```bash
docker compose exec web python manage.py seed_demo          # demo user: demo / meethalfway-demo
docker compose exec web python manage.py createsuperuser    # for the admin pages
```

- App: http://localhost (admin at `/admin/`, API docs at `/api/docs/`)
- pgAdmin: http://localhost:5050 (the PostGIS server is already registered: host `db`, port `5432`)

A secret key can be made with `python3 -c "import secrets; print(secrets.token_urlsafe(50))"`.
Stop everything with `docker compose down` (add `-v` to delete the database as well).

Locally, `docker-compose.override.yml` is used automatically: it mounts the code into the web
container and runs Django's development server, so changes show without a rebuild.

## Deploying on Azure

The live site runs on an Azure for Students virtual machine: `meethalfway-vm`, Ubuntu 24.04,
Standard B2s v2 (2 vCPUs, 8 GB) in Sweden Central, with ports 22, 80 and 443 open. It was created
in the Azure portal, because TU Dublin accounts can't use the Azure CLI's device code login. With
the CLI the same server is:

```bash
az group create -n meethalfway-rg -l swedencentral
az vm create -g meethalfway-rg -n meethalfway-vm --image Ubuntu2404 --size Standard_B2s_v2 \
  --admin-username azureuser --ssh-key-values ~/.ssh/id_ed25519.pub \
  --public-ip-sku Standard --public-ip-address-dns-name meethalfway-ca2
az vm open-port -g meethalfway-rg -n meethalfway-vm --port 80,443 --priority 900
```

First deploy, on the server (`ssh azureuser@meethalfway-ca2.swedencentral.cloudapp.azure.com`):

```bash
curl -fsSL https://get.docker.com | sudo sh && sudo usermod -aG docker azureuser   # then log in again
git clone https://github.com/gounianhao/Advanced_web_mapping_ca2.git && cd Advanced_web_mapping_ca2
cp .env.example .env    # new random passwords and secret key, plus the settings below
./docker/deploy.sh
docker compose exec web python manage.py seed_demo
docker compose exec web python manage.py createsuperuser
```

The server's `.env` adds:

```text
SITE_DOMAIN=meethalfway-ca2.swedencentral.cloudapp.azure.com
DJANGO_ALLOWED_HOSTS=meethalfway-ca2.swedencentral.cloudapp.azure.com,localhost,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=https://meethalfway-ca2.swedencentral.cloudapp.azure.com
DJANGO_SECURE_COOKIES=True
DJANGO_SECURE_SSL_REDIRECT=True
DJANGO_SECURE_HSTS_SECONDS=3600
DRF_NUM_PROXIES=2
```

- **Updates:** `./docker/deploy.sh` pulls the latest commit, rebuilds and restarts only what changed
  (`docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build`). It names the
  offline caches after the commit, so phones replace their saved files.
- **HTTPS:** `docker-compose.prod.yml` adds the `caddy` container, which gets and renews the
  certificate and redirects http to https. Nginx is no longer published, so Caddy is the only
  public container.
- **pgAdmin on the server** stays on the server's own 127.0.0.1. Reach it through SSH:
  `ssh -L 5050:localhost:5050 azureuser@meethalfway-ca2.swedencentral.cloudapp.azure.com`, then open
  http://localhost:5050.
- **Image size:** the web image went from 1.49 GB in CA1 to 754 MB by installing only the GDAL and
  GEOS run time libraries (`binutils gdal-bin`), not their development headers.

## Architecture

```mermaid
flowchart LR
    subgraph phone ["Phone or computer"]
        app["PWA in the browser, or the Android app (Cordova)<br/>Bootstrap 5 + Leaflet ES modules"]
        sw["Service worker<br/>offline caches"]
        app --> sw
    end
    sw -->|"HTTPS :443"| caddy
    sw -->|"map tiles"| osm["tile.openstreetmap.org"]
    subgraph vm ["Azure VM, Docker network meet-halfway-net (172.28.0.0/24)"]
        caddy["caddy · .50<br/>TLS (Let's Encrypt)"] --> nginx["nginx · .30<br/>static files, security headers"]
        nginx -->|":8000"| web["web · .20<br/>Django + DRF on gunicorn"]
        web -->|":5432"| db[("db · .10<br/>PostgreSQL + PostGIS")]
        pgadmin["pgadmin · .40<br/>127.0.0.1:5050"] --> db
    end
    web -->|"address search"| nominatim["OSM Nominatim"]
    web -->|"walking routes"| osrm["OSRM (FOSSGIS)"]
```

| Container | Image | Reachable from |
|---|---|---|
| `caddy` | caddy:2-alpine | the internet, ports 80 and 443 (server only) |
| `nginx` | nginx:1.27-alpine | http://localhost on a computer; only Caddy on the server |
| `web` | built from `Dockerfile` | the private network only |
| `db` | postgis/postgis:16-3.4 | the private network only |
| `pgadmin` | dpage/pgadmin4:9 | the machine itself only (127.0.0.1:5050) |

The code follows Django's MVC layout: models in `meetups/models.py`, the PostGIS queries in
`meetups/services/`, API controllers in `meetups/api.py`, page views in `meetups/views.py` and
`accounts/views.py`, and templates plus `static/js/` for the interface. The browser code is ES
modules: `core/` (API calls, map setup, small DOM helpers), `map/` (the venue layer), `planner/`
(the group planner, live tracking and walking routes) and `pages/` (one entry point per page).

## Database

```mermaid
erDiagram
    auth_user ||--o{ meetups_meetupgroup : owns
    meetups_meetupgroup ||--o{ meetups_friend : has
    meetups_venue |o--o{ meetups_meetupgroup : "destination of"
    auth_user {
        int id PK
        string username
    }
    meetups_meetupgroup {
        bigint id PK
        string name
        int owner_id FK
        int search_radius_m "50 to 2000"
        point meeting_point "SRID 4326"
        polygon hull "SRID 4326"
        float fairness_score "0 to 100"
        bigint destination_id FK "chosen venue"
        timestamp created_at
        timestamp updated_at
    }
    meetups_friend {
        bigint id PK
        bigint group_id FK
        string name "unique per group"
        string place_name
        point location "SRID 4326"
        linestring line_to_meeting "SRID 4326"
        float distance_m
        uuid share_token UK "private live link"
        point live_location "SRID 4326"
        timestamp live_updated_at
        timestamp arrived_at
        timestamp created_at
    }
    meetups_venue {
        bigint id PK
        string osm_id UK
        string name
        string category "cafe, restaurant or pub"
        string cuisine
        string address
        string opening_hours
        string website
        point location "SRID 4326"
    }
```

- **Points:** venues, friends, meeting points and live positions. **Lines:** each friend's line to
  the meeting point (and walking routes, which come from OSRM and are cached, not stored).
  **Polygons:** the group's convex hull (and the search circle, which is calculated, not stored).
- **Indexes:** a GiST index on every geometry column, a GiST index on `meetups_venue.location::geography`
  (migration `0002`) for distance searches, a B-tree index on `category` and a unique index on `osm_id`.
- The meeting point, hull, lines and distances are saved by PostGIS whenever a friend is added, moved
  or removed.

## Data

About 2,900 cafés, restaurants and pubs in Greater Dublin from OpenStreetMap, saved in
`data/dublin_venues.geojson`. Run `manage.py fetch_venues` to download them again.

## How the meeting point is found

All the spatial work runs in PostGIS. The queries are GeoDjango QuerySets in
`meetups/services/spatial.py`, with no raw SQL. A few small expressions in
`meetups/services/expressions.py` cover the PostGIS features Django has no name for:
`AsGeography`, `geodesic_distance`, `ConvexHull` and `KnnDistance`.

| Step | GeoDjango | PostGIS it runs |
|---|---|---|
| Meeting point | `Transform(Centroid(Collect(Transform("location", 2157))), 4326)` | `ST_Transform`, `ST_Centroid`, `ST_Collect` |
| Lines and distances | `geodesic_distance("location", point)` and a GEOS `LineString` | `ST_Distance` on geography |
| Group area | `ConvexHull(Collect("location"))` and `Area(AsGeography(...))` | `ST_ConvexHull`, `ST_Area` |
| Venues inside the group area | `filter(location__within=hull)` | `ST_Within` with the GiST index |
| Venues nearby | `alias(geog=AsGeography("location")).filter(geog__dwithin=(point, D(m=radius)))` | `ST_DWithin` with the geography index |
| Search circle | GEOS `buffer` in Irish Transverse Mercator | GEOS, the engine behind `ST_Buffer` |
| Nearest venues, when none are in range | `order_by(KnnDistance(AsGeography("location"), point))` | the `<->` nearest neighbour operator |
| Fairest venues | `Subquery` annotations with `Avg`, `Max` and `StdDev` | `ST_Distance`, `avg`, `max`, `stddev_pop` |
| Arrival geofence | `Q(live__dwithin=(destination, D(m=75)))` with `live=AsGeography("live_location")` | `ST_DWithin` on geography |
| Distance still to go | `geodesic_distance("live_location", "group__destination__location")` | `ST_Distance` on geography |

Shapes are worked out in Irish Transverse Mercator (EPSG:2157), so they are in metres.
Distances use the geography type, which measures on the curved Earth.

- **Venues nearby:** within the radius (300 m by default), nearest first. If nothing is in
  range, the 5 nearest are shown instead.
- **Fairness score:** `100 × (1 − standard deviation / mean distance)`, from 0 to 100: Fair (75+),
  OK (50+) or Unfair. The venues can also be ranked by the same score.
- **Arrival:** a friend has arrived once a position within 75 m of the destination comes in with a
  GPS accuracy of 75 m or better, so one weak fix can't count. The arrival is saved once (a
  conditional `UPDATE`) and only cleared when the owner chooses another place.

Venue searches use a GiST index on `location::geography`. `AsGeography` writes exactly that
expression, so PostgreSQL can answer the GeoDjango query from the index. To see the query plan
of the radius search:

```bash
docker compose exec web python manage.py explain_venue_search
```

Result for cafés within 300 m of the Spire (shortened):

```text
Limit  (actual time=65.554..65.580 rows=27 loops=1)
  ->  Sort  (Sort Key: st_distance((location)::geography, ...), name)
        ->  Bitmap Heap Scan on meetups_venue  (rows=27)
              Filter: st_dwithin((location)::geography, ..., 300)
              Rows Removed by Filter: 23
              ->  BitmapAnd
                    ->  Bitmap Index Scan on meetups_venue_location_geog_idx  (rows=111)
                          Index Cond: ((location)::geography && _st_expand(..., 300))
                    ->  Bitmap Index Scan on meetups_venue_category_df8070a2_like  (rows=1104)
                          Index Cond: ((category)::text = 'cafe'::text)
```

The geography index finds the 111 venues in the box around the 300 m circle without reading the whole
table. PostgreSQL combines that with the category index, so only 50 cafés are checked with the exact
`ST_DWithin` distance, and 27 of them are within 300 m. The other ~2,900 venues are never read.

The nearest venue search uses the same index in a different way: the plan shows
`Index Scan using meetups_venue_location_geog_idx` with `Order By: ((location)::geography <-> ...)`,
so PostgreSQL reads the venues nearest first and stops after 5.

## Walking routes

Once a place is chosen, the planner asks `GET /api/friends/{id}/route/` for one friend at a time.
Django asks the FOSSGIS OSRM server (`routing.openstreetmap.de`, walking profile) for the route
along the streets and returns it as a GeoJSON LineString with the distance and walking time. To
follow the server's usage policy, every request names the app in its User-Agent, the whole app
asks at most once a second, and each route is cached for a day. If routing is down, the straight
lines stay and the planner says so. The friend's page asks for its own route from the live
position, at most every 2 minutes.

![Walking routes from each friend to the chosen café](docs/screenshots/routes.png)

## Progressive web app

`/manifest.webmanifest` and the service worker at `/sw.js` make the site installable. The service
worker (`static/pwa/sw.js`) decides what is saved for offline use:

| Request | Strategy | Cache |
|---|---|---|
| Install | save the offline page, `app.css`, the icons and the manifest | `mh-static-<version>` |
| Pages, except `/admin/`, `/accounts/` and `/api/docs/` | network first; offline, the saved copy or the offline page | `mh-pages-<version>` |
| `GET /api/venues/` | network first; the newest 30 map areas | `mh-venues-<version>` |
| Other `GET /api/` requests, except the address search | network first; offline, the saved answer | `mh-api-<version>` |
| `/static/` files and jsDelivr | stale while revalidate | `mh-static-<version>` |
| OpenStreetMap tiles | stale while revalidate; the newest 300 tiles, only ones already seen | `mh-tiles` |
| Changes (POST, PATCH, PUT, DELETE) and address searches | network only, never saved | |

`<version>` is the git commit (set by `docker/deploy.sh`), so a new deploy replaces the old files.
Pages seen while logged out tell the service worker to delete the saved pages and API answers, so
the next person on the same phone doesn't see the last user's groups. While offline, a banner
shows and the buttons that need the server are greyed out.

![The planner offline: the last group still shows](docs/screenshots/offline.png)

## Android app

`mobile/` is an Apache Cordova project that opens the live site full screen, with the app icon and
a splash screen. It has the geolocation plugin, because Android only shows its location permission
dialog to a Cordova app that has it. Other links (OpenStreetMap, venue websites) open in the
phone's browser, and when the site can't be reached the app shows a page with **Try again**.

GitHub Actions (`.github/workflows/android.yml`) builds `app-debug.apk` whenever `mobile/` changes
and attaches it to each `v*` release. To install it, download the APK on the phone and allow
installs from the browser or files app when Android asks. To build it yourself you need Node 22,
JDK 17 and the Android SDK 36: `cd mobile && npm ci && npx cordova build android --debug`.

## User guide

1. **Register** (or log in as `demo` / `meethalfway-demo` after running `seed_demo`).
2. **Create a group** at the top of the sidebar, e.g. "Friday coffee".
3. **Add friends.** Type a name, then either type an address and press Enter and choose a result,
   press **Pick on map** and click where they are, or press **Use my location**.
4. With two or more friends the **star** shows the meeting point. Dashed lines show each friend's
   distance to it, the blue shape is the group's area and the green circle is the search area.
5. The **fairness** bar shows how evenly the travel is shared.
6. **Places to meet** lists venues around the star. Change the radius or the type, and sort by
   **Nearest** or **Fairest for everyone**. Click a place to zoom to it.
7. **Drag** a friend's marker to move them; everything is recalculated straight away. Remove a
   friend with × in the list or from their popup.
8. The layers button (top right of the map) shows or hides each layer. On a phone, the **Group**
   button opens the sidebar.
9. **Choose a place:** press **Choose** next to a place. It gets a green flag and a 75 m circle.
   Press **Chosen** to clear it again.
10. **Walking routes** appear for every friend in their colour, and the friend list shows the
    walking time, e.g. "12 min walk".
11. **Share link:** press it next to a friend. On a phone it opens the share menu; on a computer it
    copies the link.
12. **The friend** opens the link (no account needed) and presses **Start sharing**. Their page
    shows the place, their route and how far they still have to go. Within 75 m it says
    "You've arrived" and the phone vibrates. **Stop sharing** ends it.
13. **Live tracking:** while a place is chosen, the planner updates every 10 seconds with a dot for
    each friend who shares, and "420 m to go, 1 min ago" or "Arrived" in the list. A dot turns grey
    when it hasn't moved for 5 minutes.
14. **Install the app:** press **Install app** in the menu bar (Chrome, Edge, Android), or on an
    iPhone use Share, then **Add to Home Screen**. On Android you can also install the APK.

![A friend's live sharing page on a phone](docs/screenshots/live.png)

![The app on a phone](docs/screenshots/mobile.png)

## API

Interactive docs: http://localhost/api/docs/. To try the endpoints that need a login, log in at
http://localhost/accounts/login/?next=/api/docs/ first.

- `GET /api/venues/` returns all venues as GeoJSON (public). Filters: `?in_bbox=minLon,minLat,maxLon,maxLat`, `?category=cafe`
- `GET/POST /api/groups/`, `GET/PATCH/DELETE /api/groups/{id}/` manage your own groups
- `GET/POST /api/friends/?group={id}`, `PATCH/DELETE /api/friends/{id}/` manage friends; the meeting point updates straight away
- `POST /api/groups/{id}/compute/` returns the meeting point, lines, group area, fairness score and venues nearby
- `GET /api/groups/{id}/venues/?radius=300&category=cafe` lists venues around the meeting point
- `GET /api/groups/{id}/fair-venues/` lists the same venues, fairest first
- `GET /api/geocode/?q=Heuston Station` searches for an address in Dublin (OpenStreetMap Nominatim)
- `PATCH /api/groups/{id}/` with `{"destination": <venue id>}` chooses the place to meet (`null` clears it)
- `GET /api/groups/{id}/tracking/` returns each friend's live position, distance to go and arrival time (owner only)
- `GET /api/friends/{id}/route/` returns the friend's walking route to the place (or the meeting point)
- `GET/PUT/DELETE /api/live/{token}/` is the friend's private link: read the plan, send a position
  (`{"location": <GeoJSON Point>, "accuracy_m": 12}`), stop sharing. No login.
- `GET /api/live/{token}/route/` returns the walking route from the friend's live position

Friend locations are GeoJSON points, e.g. `{"type": "Point", "coordinates": [-6.2546, 53.3438]}`, and must be in
Greater Dublin. A group needs 2 to 15 friends and a radius of 50 to 2000 m. Users only ever see their
own groups (anyone else's give 404). Requests are rate limited: 300 a minute for logged-in users, 120
for visitors, 30 address searches and 60 positions a minute per live link.

![Swagger API documentation](docs/screenshots/api-docs.png)

## Security

- The live site is HTTPS only: Caddy redirects http to https, Django sends HSTS, and login and CSRF
  cookies are `Secure`. Each server has its own random passwords and secret key.
- All settings and passwords come from `.env`, which is never committed. `DEBUG` is off unless
  `.env` turns it on, and with `DEBUG` off the app refuses to start with the example secret key.
- Only Nginx is published locally, and only Caddy on the server. The database and gunicorn are only
  reachable inside the Docker network, and pgAdmin only from the machine itself.
- A live link is a random UUID that only lets its friend read the group's plan and send or remove
  their own position. Live pages tell search engines not to index them, each link has its own rate
  limit, and only the owner can see where everyone is. Removing the friend ends the link.
- gunicorn runs as an ordinary user, not root, and cannot change the app's code.
- Login and CSRF cookies are `HttpOnly` and `SameSite=Lax`. Logging out needs a POST.
- Nginx sends a Content-Security-Policy that only allows scripts, styles and fonts from the site and
  jsDelivr and map tiles from OpenStreetMap. Django adds `X-Frame-Options: DENY`, `nosniff`, a
  referrer policy and a cross-origin opener policy. Bootstrap and Leaflet from the CDN are checked
  with `integrity` hashes.
- The API checks every input (coordinates inside Greater Dublin, radius, friend limits, unique names)
  and every query goes through the Django ORM, which sends values as parameters, never as SQL text.

## Tests

```bash
docker compose exec web pytest
```

84 tests cover the spatial queries (centroid, 2 friends score 100, everyone at the same spot, radius
search, the Dublin Bay fallback, the fairness ranking, the geography index), the API (logins,
ownership, validation), live sharing (the 75 m geofence, GPS accuracy, links that end, rate limits),
walking routes (with a stand-in for OSRM: caching, the fallback to the meeting point, the service
being down), the PWA files and the pages (register, log in and out).

GitHub Actions runs them on every push against the same PostGIS image (`.github/workflows/tests.yml`).

## Known issues

- Friends share their live position through their own link; only the owner adds or moves starting points.
- Live positions only update while the friend's page is open. Phones pause web pages in the
  background, so the friend should keep the page open while walking (it keeps the screen on).
- The public routing server has fair use limits. Routes are cached and asked for at most once a
  second, but a busy server can still make them slow or show the straight lines instead.
- The APK is a debug build, not signed for the Play Store, so Android asks before installing it.
- Address search and map tiles need an internet connection. The public Nominatim service allows one
  search per second, so searches from many users at once may have to wait.
- The venue list is a snapshot of OpenStreetMap; run `fetch_venues` and `load_venues` to refresh it.
- `docker/pgadmin/servers.json` uses the database name and user from `.env.example`; change it if
  yours are different.

## Credits

- Map data, venues and address search © [OpenStreetMap](https://www.openstreetmap.org/copyright)
  contributors (ODbL), via the Overpass API and Nominatim
- Walking routes from [OSRM](https://project-osrm.org) on the [FOSSGIS](https://routing.openstreetmap.de) server
- [Leaflet](https://leafletjs.com) and [Leaflet.markercluster](https://github.com/Leaflet/Leaflet.markercluster)
- [Bootstrap](https://getbootstrap.com) and [Bootstrap Icons](https://icons.getbootstrap.com)
- [Django](https://www.djangoproject.com), [Django REST framework](https://www.django-rest-framework.org),
  [django-rest-framework-gis](https://github.com/openwisp/django-rest-framework-gis),
  [drf-spectacular](https://drf-spectacular.readthedocs.io) and [PostGIS](https://postgis.net)
- [Caddy](https://caddyserver.com) with [Let's Encrypt](https://letsencrypt.org) certificates
- [Apache Cordova](https://cordova.apache.org)
