/* Portatile 1.2.0 — service worker.
   La pagina e i suoi file si aprono anche senza rete; le chiamate a GitHub non si toccano. */
const CACHE = 'portatile-v5';
const CASA = [
  './',
  './index.html',
  './styles.css',
  './app.js',
  './fflate.min.js',
  './manifest.webmanifest',
  './icon.svg',
  './icon-192.png',
  './icon-512.png',
  './libretto-portatile.html'
];

self.addEventListener('install', (evento) => {
  evento.waitUntil(
    caches.open(CACHE).then((c) => c.addAll(CASA)).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (evento) => {
  evento.waitUntil(
    caches.keys()
      .then((chiavi) => Promise.all(chiavi.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (evento) => {
  const richiesta = evento.request;
  if (richiesta.method !== 'GET') return;
  const url = new URL(richiesta.url);
  if (url.origin !== self.location.origin) return;          // GitHub resta in rete

  if (richiesta.mode === 'navigate') {
    evento.respondWith(
      fetch(richiesta)
        .then((risposta) => {
          const copia = risposta.clone();
          caches.open(CACHE).then((c) => c.put('./index.html', copia));
          return risposta;
        })
        .catch(() => caches.match('./index.html'))
    );
    return;
  }

  evento.respondWith(
    caches.match(richiesta).then((trovata) => trovata || fetch(richiesta).then((risposta) => {
      if (risposta && risposta.ok && risposta.type === 'basic') {
        const copia = risposta.clone();
        caches.open(CACHE).then((c) => c.put(richiesta, copia));
      }
      return risposta;
    }))
  );
});
