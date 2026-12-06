/*
 * Meet Halfway - Progressive Web App support, loaded on every page.
 *
 *  - registers the service worker (static/pwa/sw.js, served at /sw.js)
 *  - shows the "Install app" button when the browser offers to install
 *  - shows the offline banner and greys out controls that need the server
 *  - after logging out, asks the worker to forget the saved groups
 */

const body = document.body;
const installButton = document.getElementById("install-app");
const offlineBanner = document.getElementById("offline-banner");

// ---------------------------------------------------------------------------
// Service worker
// ---------------------------------------------------------------------------
if ("serviceWorker" in navigator) {
  // A page that already had a worker is getting a new version after a
  // deploy: reload once so it uses the new files. On the very first visit
  // there is nothing old to replace, so don't interrupt the user.
  const hadWorker = Boolean(navigator.serviceWorker.controller);
  let reloading = false;
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (!hadWorker || reloading) return;
    reloading = true;
    window.location.reload();
  });

  navigator.serviceWorker.register(body.dataset.serviceWorker).catch((error) => {
    // The site still works without it, only not offline.
    console.warn("Offline support is not available:", error);
  });

  if (body.dataset.authenticated === "false") {
    navigator.serviceWorker.ready.then((registration) => {
      registration.active?.postMessage({ type: "clear-user-data" });
    });
  }
}

// ---------------------------------------------------------------------------
// Install button
// ---------------------------------------------------------------------------
let installPrompt = null;

window.addEventListener("beforeinstallprompt", (event) => {
  // Keep the browser's offer and show our own button instead of its banner.
  event.preventDefault();
  installPrompt = event;
  installButton.hidden = false;
});

installButton.addEventListener("click", async () => {
  if (!installPrompt) return;
  installButton.hidden = true;
  installPrompt.prompt();
  await installPrompt.userChoice;
  // The browser offers each prompt only once.
  installPrompt = null;
});

window.addEventListener("appinstalled", () => {
  installPrompt = null;
  installButton.hidden = true;
});

// ---------------------------------------------------------------------------
// Online and offline
// ---------------------------------------------------------------------------
function showConnection() {
  const offline = !navigator.onLine;
  // app.css greys out every .needs-network element while this class is set.
  document.documentElement.classList.toggle("is-offline", offline);
  offlineBanner.hidden = !offline;
}

window.addEventListener("online", showConnection);
window.addEventListener("offline", showConnection);
// A page opened from the saved copy starts offline.
showConnection();
