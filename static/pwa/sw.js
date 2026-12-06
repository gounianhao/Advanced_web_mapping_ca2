/*
 * Meet Halfway - service worker
 *
 * Saves what the app needs to keep working without a connection: the pages
 * and API answers the user last saw, the CSS and JavaScript, and the map tiles
 * they already looked at.
 *
 * Django serves this file at /sw.js and puts two constants in front of it
 * (see service_worker in meetups/views.py):
 *   CACHE_VERSION  new on every deploy, so old saved files are thrown away
 *   OFFLINE_URL    the page shown when a page isn't saved and the network is down
 */

const STATIC_CACHE = `mh-static-${CACHE_VERSION}`;
const PAGES_CACHE = `mh-pages-${CACHE_VERSION}`;
const API_CACHE = `mh-api-${CACHE_VERSION}`;
const VENUES_CACHE = `mh-venues-${CACHE_VERSION}`;
// Tiles don't change between deploys, so their cache keeps the same name.
const TILES_CACHE = "mh-tiles";

const MAX_TILES = 300;
// Each pan of the map asks for the venues in a new box; keep only the latest.
const MAX_VENUE_BOXES = 30;

// Saved when the worker installs, so the offline page has its look and icon.
const PRECACHE = [
  OFFLINE_URL,
  "/static/css/app.css",
  "/static/icons/icon.svg",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
  "/manifest.webmanifest",
];

// Pages that are never saved: logging in and the admin need fresh CSRF tokens,
// and the API docs are only useful online.
const NEVER_SAVED_PAGES = ["/admin/", "/accounts/", "/api/docs/"];

// ---------------------------------------------------------------------------
// Life cycle
// ---------------------------------------------------------------------------
self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(STATIC_CACHE)
      .then((cache) => cache.addAll(PRECACHE))
      // Take over straight away instead of waiting for every tab to close.
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  const current = [STATIC_CACHE, PAGES_CACHE, API_CACHE, VENUES_CACHE, TILES_CACHE];
  event.waitUntil(
    caches
      .keys()
      .then((names) =>
        Promise.all(
          names
            .filter((name) => name.startsWith("mh-") && !current.includes(name))
            .map((name) => caches.delete(name)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

// A logged-out page sends this, so the next person on a shared phone can't
// read the previous user's groups offline (see static/js/pwa.js).
self.addEventListener("message", (event) => {
  if (event.data?.type !== "clear-user-data") return;
  event.waitUntil(
    caches
      .keys()
      .then((names) =>
        Promise.all(
          names
            .filter((name) => name.startsWith("mh-pages-") || name.startsWith("mh-api-"))
            .map((name) => caches.delete(name)),
        ),
      ),
  );
});

// ---------------------------------------------------------------------------
// Requests
// ---------------------------------------------------------------------------
self.addEventListener("fetch", (event) => {
  const { request } = event;
  // Changes (POST, PATCH, DELETE) always go to the server and are never saved.
  if (request.method !== "GET") return;

  const url = new URL(request.url);

  if (url.origin === self.location.origin) {
    if (request.mode === "navigate") {
      if (NEVER_SAVED_PAGES.some((prefix) => url.pathname.startsWith(prefix))) return;
      event.respondWith(networkFirst(event, PAGES_CACHE, { fallbackUrl: OFFLINE_URL }));
    } else if (url.pathname.startsWith("/api/venues/")) {
      event.respondWith(networkFirst(event, VENUES_CACHE, { maxEntries: MAX_VENUE_BOXES }));
    } else if (url.pathname.startsWith("/api/geocode/")) {
      // Address searches go to Nominatim; an old answer is no use offline.
      return;
    } else if (url.pathname.startsWith("/api/")) {
      event.respondWith(networkFirst(event, API_CACHE));
    } else if (url.pathname.startsWith("/static/")) {
      event.respondWith(staleWhileRevalidate(event, STATIC_CACHE));
    }
    return;
  }

  if (url.hostname === "cdn.jsdelivr.net") {
    event.respondWith(staleWhileRevalidate(event, STATIC_CACHE));
  } else if (url.hostname === "tile.openstreetmap.org") {
    // Only tiles the user has already looked at are saved. Downloading tiles
    // in advance is against the OpenStreetMap tile policy.
    event.respondWith(staleWhileRevalidate(event, TILES_CACHE, { maxEntries: MAX_TILES }));
  }
  // Anything else goes to the network as normal.
});

// Only save complete, successful answers: not errors, redirects or opaque
// responses (whose size the browser can't see and counts as several MB).
function canSave(response) {
  return response.ok && response.type !== "opaque";
}

/** Ask the network first, and use the saved copy only when that fails. */
async function networkFirst(event, cacheName, { fallbackUrl, maxEntries } = {}) {
  const cache = await caches.open(cacheName);
  try {
    const response = await fetch(event.request);
    if (canSave(response)) {
      event.waitUntil(save(cache, event.request, response.clone(), maxEntries));
    }
    return response;
  } catch (error) {
    const saved = await cache.match(event.request);
    if (saved) return saved;
    if (fallbackUrl) {
      const fallback = await caches.match(fallbackUrl);
      if (fallback) return fallback;
    }
    return Response.error();
  }
}

/** Answer from the saved copy straight away, and refresh it from the network for next time. */
async function staleWhileRevalidate(event, cacheName, { maxEntries } = {}) {
  const cache = await caches.open(cacheName);
  const saved = await cache.match(event.request);
  const refresh = fetch(event.request).then((response) => {
    if (canSave(response)) {
      event.waitUntil(save(cache, event.request, response.clone(), maxEntries));
    }
    return response;
  });

  if (saved) {
    // Offline the refresh fails; the saved copy is still good.
    event.waitUntil(refresh.catch(() => undefined));
    return saved;
  }
  return refresh.catch(() => Response.error());
}

/** Save a response, then drop the oldest entries if the cache has a size limit. */
async function save(cache, request, response, maxEntries) {
  await cache.put(request, response);
  if (!maxEntries) return;
  // keys() lists entries oldest first, and put() moves a refreshed entry to the end.
  const keys = await cache.keys();
  const excess = keys.length - maxEntries;
  if (excess > 0) {
    await Promise.all(keys.slice(0, excess).map((key) => cache.delete(key)));
  }
}
