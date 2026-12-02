const CACHE = 'portatile-pwa-v2';
const ASSETS = [
  './?v=2',
  './index.html?v=2',
  './styles.css?v=2',
  './app.js?v=2',
  './fflate.min.js?v=2',
  './manifest.webmanifest?v=2',
  './icon.svg?v=2'
];
self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(ASSETS)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k=>k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim()));
});
self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (url.origin !== self.location.origin) return;
  e.respondWith(caches.match(e.request).then(r => r || fetch(e.request)));
});
