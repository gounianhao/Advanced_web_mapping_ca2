/*
 * Meet Halfway - places to meet.
 *
 * The venues found around the meeting point: a numbered marker on the map
 * for each one, and the same numbers in the sidebar list. Clicking a place in
 * the list flies the map to its marker.
 */

import { latLng } from "../core/base-map.js";
import { el, formatCuisine, formatDistance, icon, plural } from "../core/dom.js";
import { venuePopup } from "../map/venues-layer.js";

export function renderPlaces(planner) {
  const { els, layers, state } = planner;
  layers.places.clearLayers();
  els.venueList.replaceChildren();
  els.fallbackNote.classList.add("d-none");

  const search = state.venues;
  const features = search ? search.venues.features : [];
  els.venueEmpty.classList.toggle("d-none", Boolean(search));
  if (!search) return;

  const category = search.categories[0];
  if (search.fallback) {
    els.fallbackNote.textContent = features.length
      ? `No ${plural(category, 2)} within ${search.radius_m} m of the meeting point. Showing the ${features.length} nearest.`
      : `No ${plural(category, 2)} found.`;
    els.fallbackNote.classList.remove("d-none");
  } else if (!features.length) {
    els.fallbackNote.textContent = `No ${plural(category, 2)} found.`;
    els.fallbackNote.classList.remove("d-none");
  }

  features.forEach((feature, index) => {
    const marker = placeMarker(feature, index + 1);
    marker.addTo(layers.places);
    const item = placeListItem(feature, () => planner.flyToMarker(marker, 17));
    item.append(chooseButton(feature, state.group.destination === feature.id, planner));
    els.venueList.append(item);
  });
}

/** "Choose" makes the place the group's destination; pressing "Chosen" again clears it. */
function chooseButton(feature, chosen, planner) {
  const button = el("button", `btn btn-sm ${chosen ? "btn-success" : "btn-outline-success"} py-0 px-2 needs-network`);
  button.type = "button";
  button.setAttribute("aria-pressed", String(chosen));
  button.title = chosen ? "The group meets here. Press again to clear it." : `Meet at ${feature.properties.name}`;
  button.append(icon(chosen ? "bi-flag-fill me-1" : "bi-flag me-1"), document.createTextNode(chosen ? "Chosen" : "Choose"));
  button.addEventListener("click", () => planner.chooseDestination(feature.id));
  return button;
}

function placeMarker(feature, number) {
  const props = feature.properties;
  const badge = el("div", `place-marker place-${props.category}`, String(number));
  const marker = L.marker(latLng(feature.geometry), {
    icon: L.divIcon({ html: badge, className: "place-icon", iconSize: [26, 26], iconAnchor: [13, 13], popupAnchor: [0, -13] }),
    keyboard: true,
    title: props.name,
    zIndexOffset: 500,
  });
  marker.bindPopup(() => placePopup(props));
  return marker;
}

/** The venue popup from the venue layer, plus the distance and fairness for this group. */
function placePopup(props) {
  const box = venuePopup(props);
  box.append(el("div", "fw-semibold mt-1", `${formatDistance(props.distance_m)} from the meeting point`));
  if (props.fairness_score !== undefined) {
    box.append(el("div", "", `Fairness ${Math.round(props.fairness_score)} / 100 (${props.fairness_label})`));
    box.append(el("div", "text-body-secondary", `Longest trip ${formatDistance(props.longest_trip_m)}`));
  }
  return box;
}

function placeListItem(feature, showOnMap) {
  const props = feature.properties;
  const item = el("li", "list-group-item d-flex align-items-start gap-1 px-2 py-1");
  const button = el("button", "btn btn-link p-0 text-start text-decoration-none text-body flex-grow-1 small");
  button.type = "button";
  const facts = [formatDistance(props.distance_m)];
  if (props.fairness_score !== undefined) facts.push(`fairness ${Math.round(props.fairness_score)}`);
  if (props.cuisine) facts.push(formatCuisine(props.cuisine));
  button.append(el("span", "fw-semibold d-block", props.name), el("span", "text-body-secondary", facts.join(" · ")));
  button.addEventListener("click", showOnMap);
  item.append(button);
  return item;
}
