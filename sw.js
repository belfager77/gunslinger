// Keeps a copy of everything so the timer works offline. The network is tried
// first, so edits to the exercise lists show up as soon as they are published.
const CACHE = "gunslinger";
const FILES = [
  "./",
  "gunslinger.js",
  "manifest.webmanifest",
  "icons/icon-192.png",
  "icons/icon-512.png",
  "exercises_a.txt",
  "exercises_b.txt",
  "sounds/Push it!.wav",
  "sounds/15 seconds to go.wav",
  "sounds/And stop!.wav",
  "sounds/And switch!.wav",
];
const NETWORK_TIMEOUT = 3000; // ms before falling back to the saved copy

self.addEventListener("install", (event) => {
  self.skipWaiting();
  event.waitUntil(caches.open(CACHE).then((cache) =>
    cache.addAll(FILES.map((file) => new Request(encodeURI(file), { cache: "no-cache" })))));
});

self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

async function fromNetwork(request) {
  const response = await fetch(request.url, { cache: "no-cache" });
  if (response.ok) {
    const cache = await caches.open(CACHE);
    await cache.put(request.url, response.clone());
  }
  return response;
}

async function respond(request, network) {
  const saved = await caches.match(request.url, { ignoreSearch: true });
  if (!saved) return network;
  const timeout = new Promise((resolve) => setTimeout(resolve, NETWORK_TIMEOUT));
  const response = await Promise.race([network.catch(() => null), timeout]);
  return response && response.ok ? response : saved;
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET" || !request.url.startsWith(self.registration.scope)) return;
  const network = fromNetwork(request);
  event.respondWith(respond(request, network));
  event.waitUntil(network.catch(() => {})); // let a slow download finish saving
});
