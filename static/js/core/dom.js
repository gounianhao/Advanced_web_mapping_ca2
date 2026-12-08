/*
 * Meet Halfway - small DOM and text helpers.
 *
 * Elements are built with textContent, never innerHTML, so names typed by
 * users can never inject HTML.
 */

const CATEGORY_NAMES = {
  cafe: ["café", "cafés"],
  restaurant: ["restaurant", "restaurants"],
  pub: ["pub", "pubs"],
};

/** Phones and tablets, where the sidebar is a slide-in panel. */
export const SMALL_SCREEN = window.matchMedia("(max-width: 991.98px)");

export function el(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined && text !== null) element.textContent = text;
  return element;
}

export function icon(name) {
  const i = el("i", `bi ${name}`);
  i.setAttribute("aria-hidden", "true");
  return i;
}

export function formatDistance(metres) {
  if (metres === null || metres === undefined) return "";
  if (metres < 1000) return `${Math.round(metres)} m`;
  return `${(metres / 1000).toFixed(metres < 10000 ? 1 : 0)} km`;
}

/** A travel time: "12 min", "1 h 5 min". */
export function formatDuration(seconds) {
  const minutes = Math.max(1, Math.round(seconds / 60));
  if (minutes < 60) return `${minutes} min`;
  const rest = minutes % 60;
  return rest ? `${Math.floor(minutes / 60)} h ${rest} min` : `${minutes / 60} h`;
}

/** An OpenStreetMap cuisine tag for people: "coffee_shop;cake" -> "coffee shop, cake". */
export function formatCuisine(tag) {
  return tag ? tag.replaceAll("_", " ").replaceAll(";", ", ") : "";
}

export function formatArea(squareMetres) {
  if (squareMetres >= 10000) return `${(squareMetres / 1e6).toFixed(2)} km²`;
  return `${Math.round(squareMetres)} m²`;
}

export function plural(category, count) {
  const [one, many] = CATEGORY_NAMES[category] || [category, `${category}s`];
  return count === 1 ? one : many;
}

export function initials(name) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((word) => word[0]).join("").toUpperCase();
}
