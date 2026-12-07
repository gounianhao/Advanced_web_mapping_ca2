/*
 * Meet Halfway - planner forms and controls.
 *
 * The sidebar forms (a new group, a friend by address), Pick on map, Use my
 * location, and the radius, type and sort controls. Each one calls the
 * planner, which talks to the API and draws the answer.
 */

import { el, icon } from "../core/dom.js";
import { forgetGroupId } from "./state.js";

export function createForms(planner) {
  const { api, config, els, map, state } = planner;

  /** The name typed in the form, or null (with a message) if it can't be used yet. */
  function friendNameOrWarn() {
    const name = els.friendName.value.trim();
    if (!name) {
      planner.showError("Type your friend's name first.");
      els.friendName.focus();
      return null;
    }
    if (state.group.friends.length >= config.maxFriends) {
      planner.showError(`A group can have at most ${config.maxFriends} friends.`);
      return null;
    }
    return name;
  }

  // ---- Picking a location on the map -----------------------------------------
  function startPicking() {
    const name = friendNameOrWarn();
    if (!name) return;
    state.picking = true;
    els.pickOnMap.setAttribute("aria-pressed", "true");
    els.pickOnMap.classList.add("active");
    map.getContainer().classList.add("is-picking");
    els.mapHint.textContent = `Click the map where ${name} is. Press Esc to cancel.`;
    els.mapHint.classList.remove("d-none");
    planner.closeSidebarOnSmallScreens();
  }

  function stopPicking() {
    state.picking = false;
    els.pickOnMap.setAttribute("aria-pressed", "false");
    els.pickOnMap.classList.remove("active");
    map.getContainer().classList.remove("is-picking");
    els.mapHint.classList.add("d-none");
  }

  map.on("click", (event) => {
    if (!state.picking) return;
    const name = els.friendName.value.trim();
    if (!name) {
      stopPicking();
      return;
    }
    planner.addFriend(name, event.latlng.lat, event.latlng.lng, "Picked on the map");
  });

  els.pickOnMap.addEventListener("click", () => (state.picking ? stopPicking() : startPicking()));

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && state.picking) stopPicking();
  });

  // ---- Address search (only when the user presses Enter or the Search button)
  function shortPlaceName(displayName) {
    return displayName.split(",").slice(0, 2).join(",").trim();
  }

  function showAddressResults(results, query) {
    if (!results.length) {
      els.addressResults.replaceChildren(
        el("div", "list-group-item px-1 text-body-secondary", `Nothing found in Dublin for "${query}".`),
      );
      return;
    }
    els.addressResults.replaceChildren(
      ...results.map((place) => {
        const button = el("button", "list-group-item list-group-item-action px-1 py-1");
        button.type = "button";
        button.append(icon("bi-geo-alt me-1"), document.createTextNode(place.name));
        button.addEventListener("click", () => {
          const name = friendNameOrWarn();
          if (name) planner.addFriend(name, place.lat, place.lon, shortPlaceName(place.name));
        });
        return button;
      }),
    );
    els.addressResults.firstElementChild.focus(); // keyboard users land on the first result
  }

  els.friendForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const name = friendNameOrWarn();
    if (!name) return;
    const query = els.friendAddress.value.trim();
    if (query.length < 3) {
      planner.showError("Type at least 3 letters of an address or place, then press Enter.");
      els.friendAddress.focus();
      return;
    }
    planner.hideError();
    els.addressSearch.disabled = true;
    els.addressResults.replaceChildren(el("div", "list-group-item px-1 text-body-secondary", "Searching…"));
    try {
      const data = await api(`${config.urls.geocode}?${new URLSearchParams({ q: query })}`);
      showAddressResults(data.results, query);
    } catch (error) {
      els.addressResults.replaceChildren();
      planner.showError(error.message);
    } finally {
      els.addressSearch.disabled = false;
    }
  });

  // ---- The browser's location -------------------------------------------------
  els.useLocation.addEventListener("click", () => {
    const name = friendNameOrWarn();
    if (!name) return;
    if (!("geolocation" in navigator) || !window.isSecureContext) {
      planner.showError("Browsers only share your location on HTTPS or localhost. Search for an address or pick on the map instead.");
      return;
    }
    els.useLocation.disabled = true;
    navigator.geolocation.getCurrentPosition(
      (position) => {
        els.useLocation.disabled = false;
        planner.addFriend(name, position.coords.latitude, position.coords.longitude, "Current location");
      },
      (error) => {
        els.useLocation.disabled = false;
        planner.showError(error.code === error.PERMISSION_DENIED
          ? "Location access is blocked. Allow it in the browser, or search for an address instead."
          : "Couldn't get your location. Search for an address instead.");
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 },
    );
  });

  // ---- Groups ------------------------------------------------------------------
  els.alertClose.addEventListener("click", () => planner.hideError());

  els.groupForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const name = els.groupName.value.trim();
    if (!name) return;
    planner.hideError();
    try {
      const group = await api(config.urls.groups, { method: "POST", body: { name } });
      els.groupForm.reset();
      await planner.loadGroups(group.id);
      els.friendName.focus();
    } catch (error) {
      planner.showError(error.message);
    }
  });

  els.groupSelect.addEventListener("change", () => {
    planner.selectGroup(Number(els.groupSelect.value)).catch((error) => planner.showError(error.message));
  });

  els.groupDelete.addEventListener("click", async () => {
    if (!state.group) return;
    if (!window.confirm(`Delete the group "${state.group.name}" and all its friends?`)) return;
    try {
      await api(planner.groupUrl(state.group.id), { method: "DELETE" });
      forgetGroupId();
      await planner.loadGroups();
    } catch (error) {
      planner.showError(error.message);
    }
  });

  // ---- Radius, type and sort ---------------------------------------------------
  // Radius slider: update the label while sliding, save and search when released.
  function showRadius() {
    els.radiusValue.textContent = `${els.radius.value} m`;
  }

  let radiusTimer = null;
  els.radius.addEventListener("input", showRadius);
  els.radius.addEventListener("change", () => {
    clearTimeout(radiusTimer);
    radiusTimer = setTimeout(async () => {
      if (!state.group) return;
      const radius = Number(els.radius.value);
      try {
        await api(planner.groupUrl(state.group.id), { method: "PATCH", body: { search_radius_m: radius } });
        state.group.search_radius_m = radius;
      } catch (error) {
        planner.showError(error.message);
      }
      await planner.recalculate();
    }, 300);
  });

  els.category.addEventListener("change", () => planner.recalculate());

  document.querySelectorAll('input[name="sort"]').forEach((input) => {
    input.addEventListener("change", () => {
      state.sort = input.value;
      planner.recalculate();
    });
  });

  return { showRadius, stopPicking };
}
