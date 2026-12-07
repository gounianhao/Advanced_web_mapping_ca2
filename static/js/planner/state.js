/*
 * Meet Halfway - planner state.
 *
 * What the group planner keeps track of: the page elements it uses, the
 * selected group with the last answers from the API, and which group to open
 * next time (saved in the browser, so a reload opens the same group).
 */

const STORAGE_KEY = "meethalfway:group";

/** The sidebar and map elements the planner reads and updates. */
export function findElements() {
  const $ = (id) => document.getElementById(id);
  return {
    sidebar: $("sidebar"),
    alert: $("app-alert"),
    alertText: $("app-alert-text"),
    alertClose: $("app-alert-close"),
    groupPicker: $("group-picker"),
    groupSelect: $("group-select"),
    groupDelete: $("group-delete"),
    groupForm: $("group-form"),
    groupName: $("group-name"),
    groupPanel: $("group-panel"),
    friendList: $("friend-list"),
    friendCount: $("friend-count"),
    friendsEmpty: $("friends-empty"),
    friendForm: $("friend-form"),
    friendName: $("friend-name"),
    friendAddress: $("friend-address"),
    addressSearch: $("address-search"),
    addressResults: $("address-results"),
    pickOnMap: $("pick-on-map"),
    useLocation: $("use-location"),
    mapHint: $("map-hint"),
    busy: $("busy"),
    fairnessText: $("fairness-text"),
    fairnessMeter: $("fairness-meter"),
    fairnessBar: $("fairness-bar"),
    resultStats: $("result-stats"),
    radius: $("radius"),
    radiusValue: $("radius-value"),
    category: $("category"),
    fallbackNote: $("fallback-note"),
    venueEmpty: $("venue-empty"),
    venueList: $("venue-list"),
  };
}

export function createState() {
  return {
    groups: [],
    group: null,   // the selected group as the API returns it, including its friends
    area: null,    // { area_m2, venues_inside } from the last calculation
    venues: null,  // the last venue search: search_area, fallback, venues (GeoJSON)...
    sort: "nearest",
    picking: false,
    run: 0,        // answers to requests that a newer request has replaced are ignored
  };
}

/** The id of the group opened last time, or 0 if there is none. */
export function savedGroupId() {
  return Number(localStorage.getItem(STORAGE_KEY));
}

export function saveGroupId(id) {
  localStorage.setItem(STORAGE_KEY, String(id));
}

export function forgetGroupId() {
  localStorage.removeItem(STORAGE_KEY);
}
