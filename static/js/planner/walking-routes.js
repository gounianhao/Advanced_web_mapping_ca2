/*
 * Meet Halfway - walking routes (the group owner's side).
 *
 * Once a destination is chosen, the planner asks GET /api/friends/{id}/route/
 * for each friend in turn. The server gets the route along the streets from
 * OSRM (OpenStreetMap routing). Each route is drawn in the friend's colour
 * over their straight line, and the friend list shows "12 min walk".
 *
 * The routes are fetched one after another, never all at once, because the
 * server may only ask OSRM once per second. Routes already fetched are kept,
 * so drawing the group again doesn't ask again unless a friend has moved or
 * the destination has changed. If routing is down, the straight lines stay.
 */

import { el, formatDistance, formatDuration } from "../core/dom.js";
import { friendColour } from "./render.js";

const RETRY_AFTER_ERROR_MS = 60_000;
const RETRY_WHEN_BUSY_MS = 3_000;

export function createWalkingRoutes(planner) {
  const { api, config, els, layers, state } = planner;
  const known = new Map(); // "friend:start:destination" -> route Feature
  let fetching = false;
  let pausedUntil = 0;

  /**
   * A route is kept while the friend stays within about 100 m (3 decimals) of
   * where it was fetched from and the destination is the same. A friend who
   * shares their location moves every few seconds; this asks OSRM again only
   * once they have walked about a block.
   */
  function keyOf(friend, group) {
    const [lng, lat] = friend.location.coordinates;
    return `${friend.id}:${lng.toFixed(3)},${lat.toFixed(3)}:${group.destination}`;
  }

  const wanted = () => Boolean(state.group && state.group.destination_venue);

  /** Called at the end of every renderAll(): draw the routes we have and fetch the rest. */
  function renderRoutes() {
    drawRoutes();
    fetchMissing();
  }

  function drawRoutes() {
    layers.routes.clearLayers();
    els.friendList.querySelectorAll("[data-walk-for]").forEach((line) => { line.textContent = ""; });
    if (!wanted()) return;

    state.group.friends.forEach((friend, index) => {
      const route = known.get(keyOf(friend, state.group));
      if (!route) return;
      const { distance_m: distance, duration_s: duration } = route.properties;
      const text = `${formatDuration(duration)} walk`;
      L.geoJSON(route.geometry, {
        pane: "routes",
        style: { color: friendColour(index), weight: 5, opacity: 0.85, lineJoin: "round" },
      })
        .bindTooltip(`${friend.name}: ${text}, ${formatDistance(distance)}`, { sticky: true })
        .addTo(layers.routes);

      const line = els.friendList.querySelector(`[data-walk-for="${friend.id}"]`);
      if (line) line.replaceChildren(el("i", "bi bi-person-walking me-1"), document.createTextNode(text));
    });
  }

  /** Fetch the missing routes one friend at a time (for ... of with await). */
  async function fetchMissing() {
    if (fetching || !wanted() || Date.now() < pausedUntil) return;
    fetching = true;
    let finished = true;
    try {
      const group = state.group;
      const missing = group.friends.filter((friend) => !known.has(keyOf(friend, group)));
      for (const friend of missing) {
        // Stop if the owner picked another group or another destination meanwhile.
        if (state.group !== group || !wanted()) break;
        const key = keyOf(friend, group);
        try {
          known.set(key, await api(`${config.urls.friends}${friend.id}/route/`));
        } catch (error) {
          if (error.status === 404) continue; // the friend was just removed
          finished = false;
          if (error.status === 429) {
            pausedUntil = Date.now() + RETRY_WHEN_BUSY_MS;
            setTimeout(fetchMissing, RETRY_WHEN_BUSY_MS);
          } else {
            pausedUntil = Date.now() + RETRY_AFTER_ERROR_MS;
            planner.showError("Walking routes aren't available right now.");
          }
          break;
        }
        drawRoutes();
      }
    } finally {
      fetching = false;
    }
    // A friend may have moved while we were fetching: catch up.
    if (finished && wanted() && state.group.friends.some((friend) => !known.has(keyOf(friend, state.group)))) {
      fetchMissing();
    }
  }

  return { renderRoutes };
}
