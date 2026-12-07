/*
 * Meet Halfway - a friend's live sharing page (/live/<token>/).
 *
 * Shows the group's meeting point and destination. "Start sharing" follows
 * the phone's position with watchPosition and sends it to the private API
 * link: when the friend has moved 20 m or 30 seconds have passed, and never
 * more often than every 5 seconds. Within 75 m of the destination the server
 * marks them as arrived. No login: the token in the link is the key.
 */

import { createApi } from "../core/api.js";
import { createBaseMap, geoPoint, latLng } from "../core/base-map.js";
import { el, formatDistance, icon } from "../core/dom.js";

const MIN_GAP_MS = 5_000;       // never send more often than this
const HEARTBEAT_MS = 30_000;    // send at least this often while sharing
const MIN_MOVE_M = 20;          // ... or as soon as the friend has moved this far

const config = JSON.parse(document.getElementById("live-config").textContent);
const api = createApi(); // no CSRF token: this page doesn't use the login session
const els = {
  destination: document.getElementById("live-destination"),
  status: document.getElementById("live-status"),
  start: document.getElementById("start-sharing"),
  stop: document.getElementById("stop-sharing"),
};

const map = createBaseMap("map", { center: config.center, zoom: config.zoom });
const me = L.layerGroup().addTo(map);

let watchId = null;
let wakeLock = null;
let latest = null;      // the newest position from the phone: { lat, lng, accuracy }
let lastSent = null;    // the last position sent, with the time it was sent
let sending = false;
let arrived = false;
let ended = false;
const heartbeat = setInterval(maybeSend, MIN_GAP_MS);

// ---------------------------------------------------------------------------
// Messages
// ---------------------------------------------------------------------------
function showStatus(text, tone = "secondary") {
  els.status.className = `alert alert-${tone} small py-2 mb-0`;
  els.status.textContent = text;
}

function showSharing(on) {
  els.start.hidden = on;
  els.stop.hidden = !on;
}

function linkEnded() {
  ended = true;
  stopWatching();
  clearInterval(heartbeat);
  els.start.disabled = true;
  showSharing(false);
  showStatus("This link has ended. Ask the person who added you for a new one.", "danger");
}

function showArrival(status) {
  if (status.arrived) {
    if (!arrived) navigator.vibrate?.([200, 100, 200]);
    arrived = true;
    showStatus("You've arrived. The group can see you're here.", "success");
  } else if (status.remaining_m !== null && status.remaining_m !== undefined) {
    showStatus(`Sharing your location: ${formatDistance(status.remaining_m)} to go.`, "primary");
  } else {
    showStatus("Sharing your location.", "primary");
  }
}

// ---------------------------------------------------------------------------
// The plan: meeting point and destination
// ---------------------------------------------------------------------------
async function loadPlan() {
  let plan;
  try {
    plan = await api(config.apiUrl);
  } catch (error) {
    if (error.status === 404) linkEnded();
    else showStatus(error.message, "warning");
    return;
  }

  const points = [];
  if (plan.meeting_point) {
    const star = el("div", "meeting-marker");
    star.append(icon("bi-star-fill"));
    L.marker(latLng(plan.meeting_point), {
      icon: L.divIcon({ html: star, className: "meeting-icon", iconSize: [32, 32], iconAnchor: [16, 16] }),
      title: "The group's meeting point",
    }).addTo(map);
    points.push(latLng(plan.meeting_point));
  }

  const venue = plan.destination_venue;
  if (venue) {
    const flag = el("div", "destination-marker");
    flag.append(icon("bi-flag-fill"));
    L.marker(latLng(venue.geometry), {
      icon: L.divIcon({ html: flag, className: "destination-icon", iconSize: [34, 34], iconAnchor: [17, 17] }),
      title: `Meeting at ${venue.properties.name}`,
    }).addTo(map);
    L.circle(latLng(venue.geometry), {
      radius: plan.arrival_radius_m, interactive: false, color: "#198754", weight: 2, fillOpacity: 0.1,
    }).addTo(map);
    points.push(latLng(venue.geometry));

    const address = venue.properties.address;
    els.destination.replaceChildren(
      icon("bi-flag-fill text-success me-1"),
      document.createTextNode("Meet at "),
      el("strong", "", venue.properties.name),
      document.createTextNode(address ? `, ${address}.` : "."),
    );
  } else {
    els.destination.textContent = "No place has been chosen yet. The star is the group's meeting point.";
  }
  if (points.length) map.fitBounds(L.latLngBounds(points), { padding: [60, 60], maxZoom: 17 });

  if (plan.arrived) showArrival(plan);
}

// ---------------------------------------------------------------------------
// Sharing
// ---------------------------------------------------------------------------
function drawMe() {
  me.clearLayers();
  L.circle([latest.lat, latest.lng], { radius: latest.accuracy, interactive: false, weight: 1, fillOpacity: 0.1 }).addTo(me);
  L.circleMarker([latest.lat, latest.lng], {
    radius: 8, color: "#fff", weight: 3, fillColor: "#0d6efd", fillOpacity: 1,
  }).bindTooltip("You").addTo(me);
}

/** Send the newest position if it is time to: see MIN_GAP_MS, HEARTBEAT_MS and MIN_MOVE_M. */
async function maybeSend() {
  if (!latest || sending || ended || watchId === null) return;
  const now = Date.now();
  if (lastSent) {
    const since = now - lastSent.at;
    const moved = L.latLng(latest).distanceTo(L.latLng(lastSent));
    if (since < MIN_GAP_MS || (moved < MIN_MOVE_M && since < HEARTBEAT_MS)) return;
  }

  sending = true;
  const position = latest;
  try {
    const status = await api(config.apiUrl, {
      method: "PUT",
      body: { location: geoPoint(position.lat, position.lng), accuracy_m: Math.round(position.accuracy) },
    });
    lastSent = { ...position, at: now };
    showArrival(status);
  } catch (error) {
    if (error.status === 404) linkEnded();
    else if (error.status === 400) showStatus(`${error.message} Your position is sent again once you're back.`, "warning");
    else showStatus(`${error.message} Still trying.`, "warning");
  } finally {
    sending = false;
  }
}

async function keepScreenOn() {
  if (!("wakeLock" in navigator) || watchId === null || document.visibilityState !== "visible") return;
  try {
    wakeLock = await navigator.wakeLock.request("screen");
  } catch {
    wakeLock = null; // e.g. battery saver: sharing still works while the page is open
  }
}

function startSharing() {
  if (!("geolocation" in navigator) || !window.isSecureContext) {
    showStatus("This browser can't share your location here. Open the link over HTTPS.", "warning");
    return;
  }
  showSharing(true);
  showStatus("Finding your location…", "primary");
  watchId = navigator.geolocation.watchPosition(
    (position) => {
      const { latitude, longitude, accuracy } = position.coords;
      latest = { lat: latitude, lng: longitude, accuracy };
      drawMe();
      maybeSend();
    },
    (error) => {
      if (error.code === error.PERMISSION_DENIED) {
        stopWatching();
        showSharing(false);
        showStatus("Location access is blocked. Allow it in the browser settings, then press Start sharing.", "warning");
      } else {
        showStatus("Waiting for a GPS signal…", "warning");
      }
    },
    { enableHighAccuracy: true, maximumAge: 10_000, timeout: 20_000 },
  );
  keepScreenOn();
}

function stopWatching() {
  if (watchId !== null) navigator.geolocation.clearWatch(watchId);
  watchId = null;
  wakeLock?.release().catch(() => undefined);
  wakeLock = null;
}

async function stopSharing() {
  stopWatching();
  showSharing(false);
  me.clearLayers();
  latest = null;
  lastSent = null;
  try {
    await api(config.apiUrl, { method: "DELETE" });
    showStatus(arrived ? "You've arrived. Sharing has stopped." : "Not sharing your location.", arrived ? "success" : "secondary");
  } catch (error) {
    if (error.status === 404) linkEnded();
    else showStatus(`${error.message} Your last position may still show until you're online.`, "warning");
  }
}

els.start.addEventListener("click", startSharing);
els.stop.addEventListener("click", stopSharing);
// The browser drops the wake lock when the page is hidden; ask again when it is back.
document.addEventListener("visibilitychange", keepScreenOn);

loadPlan();
