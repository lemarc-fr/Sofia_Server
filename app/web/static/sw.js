// Service worker de la version web : rend l'app installable et consultable hors ligne.
//
// Servi à la racine (/sw.js, voir app/web/__init__.py) pour contrôler toute l'origine.
// Réseau d'abord, partout : en ligne, la page se comporte exactement comme sans service
// worker (revalidation à chaque chargement). Le cache ne sert que si le réseau échoue.

const VERSION = "4";
const SHELL_CACHE = `sofia-shell-v${VERSION}`;
const DATA_CACHE = `sofia-data-v${VERSION}`;

const SHELL = [
    "/",
    "/static/sofia.css",
    "/static/app.js",
    "/static/analytics.js",
    "/static/api.js",
    "/static/chart.js",
    "/static/gauge.js",
    "/static/i18n.js",
    "/static/pwa.js",
    "/static/remit.js",
    "/static/favicon-64.png",
    "/static/icon-192.png",
    "/static/manifest.webmanifest",
];

// Endpoints lus par la page (app/web/static/api.js)
const API_PATHS = ["/pn/total", "/b1610/total", "/weather", "/uou2t14d/total", "/agws/latest", "/remit"];

self.addEventListener("install", (event) => {
    event.waitUntil(
        caches
            .open(SHELL_CACHE)
            .then((cache) => cache.addAll(SHELL.map((url) => new Request(url, { cache: "reload" }))))
            .then(() => self.skipWaiting()),
    );
});

self.addEventListener("activate", (event) => {
    event.waitUntil(
        caches
            .keys()
            .then((keys) => Promise.all(keys.filter((key) => key !== SHELL_CACHE && key !== DATA_CACHE).map((key) => caches.delete(key))))
            .then(() => self.clients.claim()),
    );
});

/** Clé de cache d'une réponse de l'API : sans les bornes de temps, qui changent à chaque appel. */
function dataKey(url) {
    const params = new URLSearchParams(url.search);
    params.delete("time_from");
    params.delete("time_to");
    params.sort();
    const query = params.toString();
    return query ? `${url.pathname}?${query}` : url.pathname;
}

async function networkFirst(request, cacheName, key) {
    const cache = await caches.open(cacheName);
    try {
        const response = await fetch(request);
        if (response.ok) cache.put(key, response.clone()).catch(() => {});
        return response;
    } catch (error) {
        const cached = await cache.match(key);
        if (cached) return cached;
        throw error;
    }
}

self.addEventListener("fetch", (event) => {
    const request = event.request;
    if (request.method !== "GET") return;
    const url = new URL(request.url);
    if (url.origin !== self.location.origin) return;

    if (request.mode === "navigate") {
        // Seule la page d'accueil fait partie de l'app ; /docs, /visual… restent hors du cache
        if (url.pathname === "/") event.respondWith(networkFirst(request, SHELL_CACHE, "/"));
        return;
    }
    if (url.pathname.startsWith("/static/")) {
        event.respondWith(networkFirst(request, SHELL_CACHE, url.pathname));
        return;
    }
    if (API_PATHS.includes(url.pathname)) {
        event.respondWith(networkFirst(request, DATA_CACHE, dataKey(url)));
    }
});
