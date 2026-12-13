// Replace an old worker left on this origin by an earlier local application.
// Keep stored data intact and let subsequent requests reach the server.
self.addEventListener("install", event => {
    event.waitUntil(self.skipWaiting());
});

self.addEventListener("activate", event => {
    event.waitUntil((async () => {
        await self.clients.claim();
        await self.registration.unregister();
    })());
});
