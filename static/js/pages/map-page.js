/*
 * Meet Halfway - the map page (the only script map.html loads).
 *
 * Builds the base map and the venue layer for every visitor. For a logged-in
 * user it then imports the group planner, so visitors never download it.
 */

import { createBaseMap } from "../core/base-map.js";
import { addVenueLayer } from "../map/venues-layer.js";

// Settings sent by Django (MapView.get_context_data -> json_script).
const config = JSON.parse(document.getElementById("map-config").textContent);

const map = createBaseMap("map", { center: config.center, zoom: config.zoom });
const venueLayer = addVenueLayer(map, {
  url: config.urls.venues,
  statusElement: document.getElementById("venue-status"),
});

if (config.user) {
  const { startPlanner } = await import("../planner/index.js");
  startPlanner(map, config, { venueLayer });
}
