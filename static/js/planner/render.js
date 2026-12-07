/*
 * Meet Halfway - drawing the group.
 *
 * Draws the selected group on the map (friends, their lines to the meeting
 * point, the group area, the search circle and the star) and in the sidebar
 * (the friend list and the fairness score). Everything is drawn again from
 * the planner state after each answer from the API.
 */

import { latLng } from "../core/base-map.js";
import { el, formatArea, formatDistance, icon, initials, plural } from "../core/dom.js";
import { renderPlaces } from "./places.js";

const FRIEND_COLOURS = [
  "#c2185b", "#1565c0", "#2e7d32", "#ef6c00", "#6a1b9a", "#00838f", "#ad1457", "#4e342e",
  "#283593", "#558b2f", "#d84315", "#00695c", "#5d4037", "#37474f", "#827717",
];
const FAIRNESS_COLOURS = { Fair: "bg-success", OK: "bg-warning", Unfair: "bg-danger" };

/** The colour of the friend at this position in the list (markers, lines, live dots). */
export const friendColour = (index) => FRIEND_COLOURS[index % FRIEND_COLOURS.length];

/** The layers the planner draws on, and the layer switcher in the top right corner. */
export function addPlannerLayers(map, venueLayer) {
  // The group area and the search circle sit below the lines and markers.
  map.createPane("areas");
  map.getPane("areas").style.zIndex = 350;
  // Walking routes sit just above the straight lines (the overlay pane is 400).
  map.createPane("routes");
  map.getPane("routes").style.zIndex = 410;

  const layers = {
    hull: L.layerGroup().addTo(map),
    searchArea: L.layerGroup().addTo(map),
    lines: L.layerGroup().addTo(map),
    routes: L.layerGroup().addTo(map),
    places: L.layerGroup().addTo(map),
    friends: L.layerGroup().addTo(map),
    meeting: L.layerGroup().addTo(map),
    destination: L.layerGroup().addTo(map),
    live: L.layerGroup().addTo(map),
  };

  const overlays = {
    "Lines to the meeting point": layers.lines,
    "Walking routes": layers.routes,
    "Group area": layers.hull,
    "Search area": layers.searchArea,
    "Places to meet": layers.places,
    "Live locations": layers.live,
  };
  if (venueLayer) overlays["All venues"] = venueLayer;
  L.control.layers(null, overlays, { position: "topright" }).addTo(map);
  return layers;
}

export function createRenderer(planner) {
  const { map, els, layers, state } = planner;
  const friendMarkers = new Map(); // friend id -> marker

  function renderAll() {
    if (!state.group) return;
    renderFriends();
    renderMeeting();
    renderStats();
    renderPlaces(planner);
    updateGroupOption();
    planner.renderLive();
    planner.renderRoutes();
  }

  function clearMap() {
    Object.values(layers).forEach((layer) => layer.clearLayers());
    friendMarkers.clear();
  }

  function updateGroupOption() {
    const option = [...els.groupSelect.options].find((o) => Number(o.value) === state.group.id);
    if (option) option.textContent = `${state.group.name} (${state.group.friends.length})`;
  }

  // ---- Friends ---------------------------------------------------------------
  function renderFriends() {
    const friends = state.group.friends;
    els.friendCount.textContent = String(friends.length);
    els.friendsEmpty.classList.toggle("d-none", friends.length > 0);

    layers.friends.clearLayers();
    layers.lines.clearLayers();
    friendMarkers.clear();
    friends.forEach((friend, index) => {
      const colour = friendColour(index);
      const marker = friendMarker(friend, colour);
      marker.addTo(layers.friends);
      friendMarkers.set(friend.id, marker);

      if (friend.line_to_meeting) {
        const points = friend.line_to_meeting.coordinates.map(([lng, lat]) => [lat, lng]);
        L.polyline(points, { color: colour, weight: 3, opacity: 0.9, dashArray: "6 8" })
          .bindTooltip(`${friend.name}: ${formatDistance(friend.distance_m)}`, { sticky: true })
          .addTo(layers.lines);
      }
    });
    els.friendList.replaceChildren(...friends.map(friendListItem));
  }

  function friendMarker(friend, colour) {
    const badge = el("div", "friend-marker", initials(friend.name));
    badge.style.backgroundColor = colour;
    const marker = L.marker(latLng(friend.location), {
      icon: L.divIcon({
        html: badge, className: "friend-icon", iconSize: [32, 32], iconAnchor: [16, 16], popupAnchor: [0, -16],
      }),
      draggable: true,
      autoPan: true,
      keyboard: true,
      title: `${friend.name} (drag to move)`,
      zIndexOffset: 1000,
    });
    marker.bindPopup(() => friendPopup(friend));
    marker.on("dragstart", () => marker.closePopup());
    marker.on("dragend", () => planner.moveFriend(friend, marker.getLatLng()));
    return marker;
  }

  function friendPopup(friend) {
    const box = el("div", "map-popup");
    box.append(el("strong", "", friend.name));
    if (friend.place_name) box.append(el("div", "text-body-secondary", friend.place_name));
    if (friend.distance_m !== null && friend.distance_m !== undefined) {
      box.append(el("div", "", `${formatDistance(friend.distance_m)} to the meeting point`));
    }
    box.append(el("div", "text-body-secondary small", "Drag the marker to move them."));
    const remove = el("button", "btn btn-sm btn-outline-danger mt-1");
    remove.type = "button";
    remove.append(icon("bi-person-dash me-1"), document.createTextNode("Remove"));
    remove.addEventListener("click", () => planner.removeFriend(friend));
    box.append(remove);
    return box;
  }

  function friendListItem(friend, index) {
    const item = el("li", "friend-item d-flex align-items-center gap-2 py-1");

    const dot = el("span", "friend-dot");
    dot.style.backgroundColor = friendColour(index);
    dot.setAttribute("aria-hidden", "true");

    const show = el("button", "btn btn-link btn-sm p-0 text-start text-decoration-none text-body flex-grow-1");
    show.type = "button";
    show.title = `Show ${friend.name} on the map`;
    const details = [friend.place_name, formatDistance(friend.distance_m)].filter(Boolean).join(" · ");
    // Filled in by live-tracking.js and walking-routes.js once a destination is chosen.
    const walk = el("span", "live-state d-block text-body-secondary");
    walk.dataset.walkFor = friend.id;
    const live = el("span", "live-state d-block text-body-secondary");
    live.dataset.liveFor = friend.id;
    show.append(el("span", "fw-semibold d-block", friend.name), el("span", "d-block text-body-secondary", details), walk, live);
    show.addEventListener("click", () => {
      const marker = friendMarkers.get(friend.id);
      if (marker) flyToMarker(marker, 15);
    });

    const share = el("button", "btn btn-sm btn-outline-primary border-0 text-nowrap");
    share.type = "button";
    share.title = `Send ${friend.name} a link to share their location`;
    share.append(icon("bi-link-45deg me-1"), document.createTextNode("Share link"));
    share.addEventListener("click", () => planner.shareLink(friend, share));

    const remove = el("button", "btn btn-sm btn-outline-danger border-0");
    remove.type = "button";
    remove.title = `Remove ${friend.name}`;
    remove.setAttribute("aria-label", `Remove ${friend.name}`);
    remove.append(icon("bi-x-lg"));
    remove.addEventListener("click", () => planner.removeFriend(friend));

    item.append(dot, show, share, remove);
    return item;
  }

  // ---- Meeting point, group area and search circle ---------------------------
  function renderMeeting() {
    layers.meeting.clearLayers();
    layers.hull.clearLayers();
    layers.searchArea.clearLayers();
    const group = state.group;

    if (group.hull) {
      L.geoJSON(group.hull, {
        pane: "areas",
        interactive: false,
        style: { color: "#0d6efd", weight: 2, fillColor: "#0d6efd", fillOpacity: 0.08 },
      }).addTo(layers.hull);
    }
    if (state.venues && state.venues.search_area) {
      L.geoJSON(state.venues.search_area, {
        pane: "areas",
        interactive: false,
        style: { color: "#198754", weight: 2, dashArray: "4 6", fillColor: "#198754", fillOpacity: 0.06 },
      }).addTo(layers.searchArea);
    }
    if (group.meeting_point) {
      const star = el("div", "meeting-marker");
      star.append(icon("bi-star-fill"));
      L.marker(latLng(group.meeting_point), {
        icon: L.divIcon({ html: star, className: "meeting-icon", iconSize: [36, 36], iconAnchor: [18, 18], popupAnchor: [0, -18] }),
        keyboard: true,
        title: "Meeting point",
        zIndexOffset: 2000,
      })
        .bindPopup(meetingPopup)
        .addTo(layers.meeting);
    }
  }

  function meetingPopup() {
    const group = state.group;
    const [lat, lng] = latLng(group.meeting_point);
    const box = el("div", "map-popup");
    box.append(el("strong", "", "Meeting point"));
    if (group.fairness_score !== null) {
      box.append(el("div", "", `Fairness ${Math.round(group.fairness_score)} / 100 (${group.fairness_label})`));
    }
    box.append(el("div", "text-body-secondary small", `${lat.toFixed(5)}, ${lng.toFixed(5)}`));
    const link = el("a", "", "Open in OpenStreetMap");
    link.href = `https://www.openstreetmap.org/?mlat=${lat.toFixed(5)}&mlon=${lng.toFixed(5)}#map=17/${lat.toFixed(5)}/${lng.toFixed(5)}`;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    box.append(link);
    return box;
  }

  // ---- Fairness score and trip statistics ------------------------------------
  function renderStats() {
    const group = state.group;
    const meter = els.fairnessMeter;
    const score = group.fairness_score;

    if (score === null || score === undefined) {
      const missing = 2 - group.friends.length;
      els.fairnessText.textContent = missing > 0 ? "Add two friends" : "Not worked out yet";
      els.fairnessBar.style.width = "0%";
      els.fairnessBar.className = "progress-bar";
      meter.setAttribute("aria-valuenow", "0");
      meter.setAttribute("aria-valuetext", "No score yet");
      els.resultStats.textContent = missing > 0
        ? `Add ${missing} more friend${missing === 1 ? "" : "s"} to find a meeting point.`
        : "";
      return;
    }

    const rounded = Math.round(score);
    const label = group.fairness_label;
    els.fairnessText.textContent = `${rounded} / 100 · ${label}`;
    els.fairnessBar.style.width = `${Math.max(score, 3)}%`;
    els.fairnessBar.className = `progress-bar ${FAIRNESS_COLOURS[label] || ""}`;
    meter.setAttribute("aria-valuenow", String(rounded));
    meter.setAttribute("aria-valuetext", `${rounded} out of 100, ${label}`);

    const parts = [];
    const distances = group.friends.map((f) => f.distance_m).filter((d) => d !== null && d !== undefined);
    if (distances.length) {
      const mean = distances.reduce((sum, d) => sum + d, 0) / distances.length;
      parts.push(`Average trip ${formatDistance(mean)}`, `longest ${formatDistance(Math.max(...distances))}`);
    }
    if (state.area && state.area.area_m2) {
      const category = els.category.value;
      const inside = state.area.venues_inside[category] || 0;
      parts.push(`group area ${formatArea(state.area.area_m2)} with ${inside} ${plural(category, inside)} inside`);
    }
    els.resultStats.textContent = parts.length ? `${parts.join(" · ")}.` : "";
  }

  // ---- Moving the map --------------------------------------------------------
  function fitToGroup() {
    const points = state.group.friends.map((friend) => latLng(friend.location));
    if (state.group.meeting_point) points.push(latLng(state.group.meeting_point));
    if (points.length === 1) map.setView(points[0], 15);
    if (points.length > 1) map.fitBounds(L.latLngBounds(points), { padding: [40, 40], maxZoom: 16 });
  }

  function flyToMarker(marker, zoom) {
    planner.closeSidebarOnSmallScreens();
    map.once("moveend", () => marker.openPopup());
    map.flyTo(marker.getLatLng(), Math.max(map.getZoom(), zoom));
  }

  return { renderAll, clearMap, fitToGroup, flyToMarker };
}
