/*
 * Meet Halfway - REST API calls.
 *
 * createApi(csrfToken) returns api(url, { method, body }). It sends and reads
 * JSON, adds the CSRF token to every change, and turns each failure into an
 * ApiError whose message can be shown to the user as it is.
 */

/** A failed API call. status is the HTTP status, or null when no answer came back. */
export class ApiError extends Error {
  constructor(message, status = null) {
    super(message);
    this.status = status;
  }
}

function errorMessage(data, status) {
  if (data && typeof data.detail === "string") return data.detail;
  if (data && typeof data === "object") {
    // Field errors look like {"location": ["..."], "name": ["..."]}
    const messages = Object.values(data).flat().filter((m) => typeof m === "string");
    if (messages.length) return messages.join(" ");
  }
  return `Something went wrong (error ${status}). Please try again.`;
}

/**
 * An api() function that sends Django's CSRF token with every change. Pages
 * that don't use the login session (a friend's live link) pass no token.
 */
export function createApi(csrfToken = null) {
  return async function api(url, { method = "GET", body } = {}) {
    const headers = { Accept: "application/json" };
    if (method !== "GET" && csrfToken) headers["X-CSRFToken"] = csrfToken;
    if (body !== undefined) headers["Content-Type"] = "application/json";

    let response;
    try {
      response = await fetch(url, {
        method,
        headers,
        credentials: "same-origin",
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch (error) {
      // fetch() only throws when no answer came back: either the device is
      // offline (and the service worker had nothing saved) or the server is down.
      if (error instanceof TypeError && !navigator.onLine) {
        throw new ApiError("You're offline. Try again when you're connected.");
      }
      throw new ApiError("Can't reach the server. Check your connection and try again.");
    }
    if (response.status === 204) return null;
    const data = await response.json().catch(() => null);
    if (response.status === 403) {
      throw new ApiError("Your session has ended. Reload the page and log in again.", 403);
    }
    if (!response.ok) throw new ApiError(errorMessage(data, response.status), response.status);
    return data;
  };
}
