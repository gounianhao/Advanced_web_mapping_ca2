/*
 * Meet Halfway - group planner (only loaded for logged-in users).
 *
 * Pick or create a group, add friends (address search, a click on the map or
 * the browser's location) and drag them around. Every change is sent to the
 * REST API, which asks PostGIS for the meeting point, each friend's line to
 * it, the group's area, the search circle, the fairness score and places to
 * meet. The planner then draws the answer on the map and in the sidebar.
 *
 * The parts share one `planner` object: the map, config, api, page elements,
 * state and layers, plus the functions each part adds to it.
 *   state.js    page elements, the selected group and the saved group id
 *   render.js   drawing the group on the map and in the sidebar
 *   places.js   the "Places to meet" list and its numbered markers
 *   forms.js    the sidebar forms and controls, and picking on the map
 *   live-tracking.js  the destination, share links and friends' live positions
 *   walking-routes.js the walking route from each friend (OSRM), once a destination is chosen
 *   index.js    this file: messages, API calls and the start
 * A part calls another part's functions as planner.name(), when an event
 * happens, so the parts don't depend on the order they are created in.
 */

import { createApi } from "../core/api.js";
import { geoPoint } from "../core/base-map.js";
import { SMALL_SCREEN } from "../core/dom.js";
import { createForms } from "./forms.js";
import { createLiveTracking } from "./live-tracking.js";
import { createWalkingRoutes } from "./walking-routes.js";
import { addPlannerLayers, createRenderer } from "./render.js";
import { createState, findElements, saveGroupId, savedGroupId } from "./state.js";

/** Start the planner on the map page. The venue layer is added to the layer switcher. */
export function startPlanner(map, config, { venueLayer } = {}) {
  const planner = {
    map,
    config,
    api: createApi(config.csrfToken),
    els: findElements(),
    state: createState(),
    layers: addPlannerLayers(map, venueLayer),
  };
  Object.assign(planner, createMessages(planner));
  Object.assign(planner, createRenderer(planner));
  Object.assign(planner, createActions(planner));
  Object.assign(planner, createForms(planner));
  Object.assign(planner, createLiveTracking(planner));
  Object.assign(planner, createWalkingRoutes(planner));

  const { els } = planner;
  els.radius.min = config.radius.min; // min and max first, or the value would be clamped
  els.radius.max = config.radius.max;
  els.radius.value = config.radius.default;
  planner.showRadius();

  planner.loadGroups().catch((error) => planner.showError(error.message));
  return planner;
}

// ---------------------------------------------------------------------------
// Messages, the "busy" spinner and the sidebar on small screens
// ---------------------------------------------------------------------------
function createMessages({ els }) {
  let busyCount = 0;
  const sidebar = () => window.bootstrap.Offcanvas.getOrCreateInstance(els.sidebar);

  function showError(message) {
    els.alertText.textContent = message;
    els.alert.classList.remove("d-none");
    if (SMALL_SCREEN.matches && window.bootstrap) sidebar().show();
  }

  function hideError() {
    els.alert.classList.add("d-none");
  }

  function setBusy(on) {
    busyCount = Math.max(0, busyCount + (on ? 1 : -1));
    els.busy.classList.toggle("d-none", busyCount === 0);
  }

  function closeSidebarOnSmallScreens() {
    if (SMALL_SCREEN.matches && window.bootstrap) sidebar().hide();
  }

  return { showError, hideError, setBusy, closeSidebarOnSmallScreens };
}

// ---------------------------------------------------------------------------
// Groups and friends: REST API calls
// ---------------------------------------------------------------------------
function createActions(planner) {
  const { api, config, els, map, state } = planner;
  const groupUrl = (id) => `${config.urls.groups}${id}/`;
  const friendUrl = (id) => `${config.urls.friends}${id}/`;

  function searchQuery() {
    return new URLSearchParams({ radius: els.radius.value, category: els.category.value }).toString();
  }

  async function loadGroups(selectId) {
    state.groups = await api(config.urls.groups);
    els.groupSelect.replaceChildren(
      ...state.groups.map((group) => new Option(`${group.name} (${group.friend_count})`, group.id)),
    );
    els.groupPicker.classList.toggle("d-none", state.groups.length === 0);

    const wanted = [selectId, savedGroupId()].find((id) => state.groups.some((group) => group.id === id));
    const id = wanted !== undefined ? wanted : state.groups.length ? state.groups[0].id : null;
    if (id === null) {
      showNoGroup();
      return;
    }
    els.groupSelect.value = String(id);
    await selectGroup(id);
  }

  function showNoGroup() {
    state.group = null;
    state.area = null;
    state.venues = null;
    planner.clearMap();
    els.groupPanel.classList.add("d-none");
  }

  async function selectGroup(id) {
    planner.hideError();
    planner.stopPicking();
    saveGroupId(id);
    state.group = await api(groupUrl(id));
    state.area = null;
    state.venues = null;
    els.groupPanel.classList.remove("d-none");
    els.radius.value = state.group.search_radius_m;
    planner.showRadius();
    planner.renderAll();
    await recalculate({ fit: true });
  }

  /**
   * Ask PostGIS for the meeting point, lines, area, fairness and places
   * (POST /api/groups/{id}/compute/), then redraw everything.
   */
  async function recalculate({ fit = false } = {}) {
    const group = state.group;
    if (!group) return;
    const run = ++state.run;

    if (group.friends.length < 2) {
      // Not enough friends: the API has already cleared the saved results.
      Object.assign(group, { meeting_point: null, hull: null, fairness_score: null, fairness_label: null });
      group.friends.forEach((friend) => Object.assign(friend, { line_to_meeting: null, distance_m: null }));
      state.area = null;
      state.venues = null;
      planner.renderAll();
      if (fit) planner.fitToGroup();
      return;
    }

    planner.setBusy(true);
    try {
      const result = await api(`${groupUrl(group.id)}compute/?${searchQuery()}`, { method: "POST" });
      let venues = result.venues;
      if (state.sort === "fairest") {
        venues = await api(`${groupUrl(group.id)}fair-venues/?${searchQuery()}`);
      }
      if (run !== state.run) return;
      state.group = result.group;
      state.area = result.area;
      state.venues = venues;
      planner.renderAll();
      if (fit) planner.fitToGroup();
    } catch (error) {
      if (run !== state.run) return;
      planner.showError(error.message);
      planner.renderAll(); // e.g. puts a dragged marker back where the server has it
    } finally {
      planner.setBusy(false);
    }
  }

  async function addFriend(name, lat, lng, placeName) {
    planner.hideError();
    planner.stopPicking();
    planner.setBusy(true);
    try {
      const friend = await api(config.urls.friends, {
        method: "POST",
        body: { group: state.group.id, name, place_name: placeName.slice(0, 255), location: geoPoint(lat, lng) },
      });
      state.group.friends.push(friend);
      els.friendForm.reset();
      els.addressResults.replaceChildren();
      await recalculate({ fit: true });
      if (!SMALL_SCREEN.matches) els.friendName.focus();
    } catch (error) {
      planner.showError(error.message);
    } finally {
      planner.setBusy(false);
    }
  }

  async function moveFriend(friend, position) {
    planner.hideError();
    try {
      const updated = await api(friendUrl(friend.id), {
        method: "PATCH",
        body: { location: geoPoint(position.lat, position.lng), place_name: "Moved on the map" },
      });
      state.group.friends = state.group.friends.map((f) => (f.id === updated.id ? updated : f));
    } catch (error) {
      planner.showError(error.message); // e.g. dragged outside Dublin; the marker is put back below
    }
    await recalculate();
  }

  async function removeFriend(friend) {
    if (!window.confirm(`Remove ${friend.name} from the group?`)) return;
    planner.hideError();
    try {
      await api(friendUrl(friend.id), { method: "DELETE" });
      state.group.friends = state.group.friends.filter((f) => f.id !== friend.id);
      map.closePopup();
      await recalculate();
    } catch (error) {
      planner.showError(error.message);
    }
  }

  return { groupUrl, loadGroups, selectGroup, recalculate, addFriend, moveFriend, removeFriend };
}
