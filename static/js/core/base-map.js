/*
 * Meet Halfway - the base map.
 *
 * Draws the OpenStreetMap base map, and converts between GeoJSON points
 * (longitude first) and Leaflet positions (latitude first).
 *
 * Leaflet itself is a classic script from the CDN, so it is the global L.
 */

/** An OpenStreetMap map in the element with this id, with a metric scale bar. */
export function createBaseMap(elementId, { center, zoom }) {
  const map = L.map(elementId, {
    center, // [lat, lon]
    zoom,
  });

  // OpenStreetMap base tiles. The tile servers require a Referer header,
  // so the tile images are allowed to send the site's origin.
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    referrerPolicy: "strict-origin-when-cross-origin",
    // Ask for tiles with CORS, so the service worker can see and save the real
    // image instead of an "opaque" response the browser counts as several MB.
    crossOrigin: "anonymous",
    attribution:
      '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(map);

  // Metric scale bar in the bottom-left corner.
  L.control.scale({ imperial: false }).addTo(map);
  return map;
}

/** A GeoJSON point as a Leaflet [lat, lng]. GeoJSON is [lon, lat]. */
export const latLng = (point) => [point.coordinates[1], point.coordinates[0]];

/** A Leaflet position as a GeoJSON point, rounded to 6 decimals (about 10 cm). */
export const geoPoint = (lat, lng) => ({
  type: "Point",
  coordinates: [Number(lng.toFixed(6)), Number(lat.toFixed(6))],
});
