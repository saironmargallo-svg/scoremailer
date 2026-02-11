self.addEventListener('install', (e) => {
  self.skipWaiting();
});
self.addEventListener('activate', (e) => {
  // cleanup old caches if needed
});
self.addEventListener('fetch', (e) => {
  // network-first; no special caching
});
