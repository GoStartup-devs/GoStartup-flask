/* GoStartup service worker (served at /sw.js so that its scope is the whole site).
 *
 * - Precaches the shell: CSS, JS, icons, the manifest and the offline page.
 * - Pages (HTML): network first. A page is stored for offline use only when the
 *   server allows it (signed-in pages are sent with "Cache-Control: private,
 *   no-store" and are never stored). Offline, a stored page or the offline page
 *   is shown.
 * - Static files: network first, cached copy when offline (so CSS/JS edits are
 *   visible immediately during development).
 * - Only GET requests of this origin are handled: POST requests (forms) and the
 *   JSON API always go to the network and are never cached.
 *
 * Bump VERSION when the list of precached files changes.
 */
"use strict";

var VERSION = "gostartup-v2";
var SHELL_CACHE = VERSION + "-shell";
var PAGE_CACHE = VERSION + "-pages";
var OFFLINE_URL = "/offline";

var SHELL_FILES = [
  OFFLINE_URL,
  "/static/css/style.css",
  "/static/css/projects.css",
  "/static/js/app.js",
  "/static/js/projects.js",
  "/static/js/live.js",
  "/static/manifest.webmanifest",
  "/static/img/logo.svg",
  "/static/img/logo-light.svg",
  "/static/img/icons/icon-192.png",
  "/static/img/icons/icon-512.png",
  "/static/img/icons/icon-maskable-192.png",
  "/static/img/icons/icon-maskable-512.png",
  "/static/img/icons/apple-touch-icon.png"
];

self.addEventListener("install", function (event) {
  event.waitUntil(
    caches.open(SHELL_CACHE).then(function (cache) {
      // credentials "omit": the offline page is fetched without the session cookie
      return cache.addAll(SHELL_FILES.map(function (url) {
        return new Request(url, { cache: "reload", credentials: "omit" });
      }));
    }).then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener("activate", function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.filter(function (key) {
        return key.indexOf("gostartup-") === 0 && key.indexOf(VERSION + "-") !== 0;
      }).map(function (key) { return caches.delete(key); }));
    }).then(function () { return self.clients.claim(); })
  );
});

function isHtmlRequest(request) {
  if (request.mode === "navigate") { return true; }
  var accept = request.headers.get("Accept") || "";
  return accept.indexOf("text/html") !== -1;
}

function mayStorePage(response) {
  if (!response || !response.ok || response.type !== "basic") { return false; }
  var cacheControl = (response.headers.get("Cache-Control") || "").toLowerCase();
  return cacheControl.indexOf("no-store") === -1 && cacheControl.indexOf("private") === -1;
}

function pageNetworkFirst(request) {
  return fetch(request).then(function (response) {
    if (mayStorePage(response)) {
      var copy = response.clone();
      caches.open(PAGE_CACHE).then(function (cache) { cache.put(request, copy); });
    }
    return response;
  }).catch(function () {
    return caches.open(PAGE_CACHE).then(function (cache) {
      return cache.match(request);
    }).then(function (cached) {
      return cached || caches.match(OFFLINE_URL);
    });
  });
}

function staticNetworkFirst(request) {
  return fetch(request).then(function (response) {
    if (response && response.ok && response.type === "basic") {
      var copy = response.clone();
      caches.open(SHELL_CACHE).then(function (cache) { cache.put(request, copy); });
    }
    return response;
  }).catch(function () {
    return caches.match(request, { ignoreSearch: true });
  });
}

self.addEventListener("fetch", function (event) {
  var request = event.request;
  if (request.method !== "GET") { return; }              // forms: network only
  var url = new URL(request.url);
  if (url.origin !== self.location.origin) { return; }
  if (url.pathname.indexOf("/api/") === 0 || url.pathname === "/sw.js") { return; }

  if (url.pathname.indexOf("/static/") === 0) {
    event.respondWith(staticNetworkFirst(request));
  } else if (isHtmlRequest(request)) {
    event.respondWith(pageNetworkFirst(request));
  }
});
