/*
 * Meet Halfway - destination and live locations (the group owner's side).
 *
 * The owner chooses one of the places to meet as the destination. Each friend
 * has a private link (Share link) that shares their position. While a group is
 * open and this tab is visible, the planner asks GET /api/groups/{id}/tracking/
 * every 10 seconds. A friend who shares is moved by the server to where their
 * phone is, so when a friend's location has changed the planner works the
 * meeting point, lines and places out again. A friend within 75 m of the
 * destination is shown as arrived.
 */

import { latLng } from "../core/base-map.js";
import { el, formatDistance, icon } from "../core/dom.js";
import { friendColour } from "./render.js";

const POLL_MS = 10_000;
const STALE_MS = 5 * 60_000; // no new position for 5 minutes: shown in grey
const DOT_MIN_GAP_M = 20;     // the live dot only shows when it is away from the friend's marker

/** Whether two GeoJSON points are the same place (to about 10 cm). */
function samePlace(a, b) {
  return Math.abs(a.coordinates[0] - b.coordinates[0]) < 1e-6 && Math.abs(a.coordinates[1] - b.coordinates[1]) < 1e-6;
}

function timeAgo(iso) {
  const seconds = Math.max(0, (Date.now() - Date.parse(iso)) / 1000);
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.round(seconds / 60)} min ago`;
  return `${Math.round(seconds / 3600)} h ago`;
}

export function createLiveTracking(planner) {
  const { api, config, els, layers, state } = planner;
  let timer = null;
  let pollingGroupId = null;

  // ---- Choosing the destination ------------------------------------------------
  /** Make this venue the destination, or clear it if it already is. */
  async function chooseDestination(venueId) {
    const group = state.group;
    if (!group) return;
    planner.hideError();
    const destination = group.destination === venueId ? null : venueId;
    try {
      const updated = await api(planner.groupUrl(group.id), { method: "PATCH", body: { destination } });
      group.destination = updated.destination;
      group.destination_venue = updated.destination_venue;
      // The server clears every arrival when the destination changes.
      group.friends.forEach((friend) => { friend.arrived_at = null; });
      state.tracking = null;
      planner.renderAll();
    } catch (error) {
      planner.showError(error.message);
    }
  }

  // ---- Sharing a friend's private link --------------------------------------------
  async function shareLink(friend, button) {
    const text = `Share your location with ${state.group.name} on the way to the meeting place.`;
    if (navigator.share) {
      try {
        await navigator.share({ title: "Meet Halfway", text, url: friend.share_url });
        return;
      } catch (error) {
        if (error.name === "AbortError") return; // the user closed the share sheet
      }
    }
    if (navigator.clipboard && window.isSecureContext) {
      try {
        await navigator.clipboard.writeText(friend.share_url);
        button.replaceChildren(icon("bi-check-lg me-1"), document.createTextNode("Copied"));
        setTimeout(() => button.replaceChildren(icon("bi-link-45deg me-1"), document.createTextNode("Share link")), 2000);
        return;
      } catch {
        // Clipboard refused (e.g. no permission): show the link instead.
      }
    }
    window.prompt(`Send this link to ${friend.name}:`, friend.share_url);
  }

  // ---- Drawing ---------------------------------------------------------------------
  /** Called at the end of every renderAll(): the destination, live dots and polling. */
  function renderLive() {
    layers.destination.clearLayers();
    const venue = state.group && state.group.destination_venue;
    if (venue) {
      const flag = el("div", "destination-marker");
      flag.append(icon("bi-flag-fill"));
      L.marker(latLng(venue.geometry), {
        icon: L.divIcon({ html: flag, className: "destination-icon", iconSize: [34, 34], iconAnchor: [17, 17], popupAnchor: [0, -17] }),
        keyboard: true,
        title: `Meeting at ${venue.properties.name}`,
        zIndexOffset: 2500,
      })
        .bindPopup(() => el("strong", "", `Meeting at ${venue.properties.name}`))
        .addTo(layers.destination);
      L.circle(latLng(venue.geometry), {
        radius: config.arrivalRadius,
        interactive: false,
        color: "#198754",
        weight: 2,
        fillOpacity: 0.1,
      }).addTo(layers.destination);
    }
    drawLive();
    syncPolling();
  }

  /** The latest live data for a friend: from the last poll, or from the group itself. */
  function liveOf(friend) {
    const tracked = state.tracking && state.tracking.groupId === state.group.id && state.tracking.friends.get(friend.id);
    return tracked || friend;
  }

  function drawLive() {
    layers.live.clearLayers();
    if (!state.group) return;
    const hasDestination = Boolean(state.group.destination_venue);

    state.group.friends.forEach((friend, index) => {
      const live = liveOf(friend);
      const stale = live.live_updated_at && Date.now() - Date.parse(live.live_updated_at) > STALE_MS;
      // A rough GPS fix doesn't move the friend, so their live dot can be away from their marker.
      const away = live.live_location
        && L.latLng(latLng(live.live_location)).distanceTo(L.latLng(latLng(friend.location))) > DOT_MIN_GAP_M;
      if (hasDestination && away) {
        const dot = el("div", `live-dot${stale ? " is-stale" : ""}`);
        dot.style.backgroundColor = friendColour(index);
        L.marker(latLng(live.live_location), {
          icon: L.divIcon({ html: dot, className: "live-icon", iconSize: [18, 18], iconAnchor: [9, 9] }),
          title: `${friend.name} (live)`,
          zIndexOffset: 1500,
        })
          .bindTooltip(`${friend.name}: ${statusText(live)}`)
          .addTo(layers.live);
      }

      const line = els.friendList.querySelector(`[data-live-for="${friend.id}"]`);
      if (line) {
        line.textContent = hasDestination || live.live_location ? statusText(live) : "";
        line.classList.toggle("is-arrived", Boolean(live.arrived_at));
      }
    });
  }

  function statusText(live) {
    if (live.arrived_at) return "Arrived";
    if (!live.live_location) return "Not sharing yet";
    const parts = [];
    if (live.remaining_m !== null && live.remaining_m !== undefined) parts.push(`${formatDistance(live.remaining_m)} to go`);
    else parts.push("Sharing live");
    parts.push(timeAgo(live.live_updated_at));
    return parts.join(", ");
  }

  // ---- Polling -------------------------------------------------------------------
  function syncPolling() {
    const wanted = state.group && document.visibilityState === "visible" ? state.group.id : null;
    if (wanted === pollingGroupId) return;
    clearInterval(timer);
    timer = null;
    pollingGroupId = wanted;
    if (wanted === null) return;
    poll();
    timer = setInterval(poll, POLL_MS);
  }

  async function poll() {
    const groupId = pollingGroupId;
    try {
      const data = await api(`${planner.groupUrl(groupId)}tracking/`);
      if (groupId !== pollingGroupId || !state.group || state.group.id !== groupId) return;
      state.tracking = { groupId, friends: new Map(data.friends.map((friend) => [friend.id, friend])) };
      drawLive();
      // Someone who shares has moved: redo the meeting point, lines, fairness and places.
      const moved = state.group.friends.some((friend) => {
        const tracked = state.tracking.friends.get(friend.id);
        return tracked && tracked.location && !samePlace(tracked.location, friend.location);
      });
      if (moved) planner.recalculate();
    } catch (error) {
      // Offline or the server is busy: keep the last positions and try again next time.
      console.warn("Could not update the live locations:", error.message);
    }
  }

  // Stop asking while the tab is hidden, and catch up as soon as it is shown again.
  document.addEventListener("visibilitychange", syncPolling);

  return { chooseDestination, shareLink, renderLive };
}
