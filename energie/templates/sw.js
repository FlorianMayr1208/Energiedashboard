/* Service Worker – wird mit Root-Scope unter /sw.js ausgeliefert. Version {{ version }} */
const CACHE = 'energie-{{ version }}';
const SHELL = {{ shell | tojson }};

self.addEventListener('install', (ereignis) => {
  ereignis.waitUntil(
    caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()),
  );
});

self.addEventListener('activate', (ereignis) => {
  ereignis.waitUntil(
    caches.keys()
      .then((namen) => Promise.all(namen.filter((n) => n !== CACHE).map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (ereignis) => {
  const anfrage = ereignis.request;
  if (anfrage.method !== 'GET') return; // Speichern/Ändern/Löschen nie aus dem Cache
  const url = new URL(anfrage.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith('/api/export') || url.pathname.startsWith('/api/orte')) return;
  if (url.pathname.startsWith('/static/')) {
    ereignis.respondWith(staleWhileRevalidate(anfrage));
  } else {
    ereignis.respondWith(netzZuerst(anfrage));
  }
});

/** HTML und API: immer frisch vom Server, offline der letzte Stand (markiert). */
async function netzZuerst(anfrage) {
  try {
    const antwort = await fetch(anfrage);
    if (antwort.ok) {
      const kopie = antwort.clone();
      caches.open(CACHE).then((c) => c.put(anfrage, kopie));
    }
    return antwort;
  } catch (fehler) {
    const treffer = await caches.match(anfrage, { ignoreSearch: anfrage.mode === 'navigate' });
    if (treffer) {
      const kopf = new Headers(treffer.headers);
      kopf.set('X-Offline', '1');
      return new Response(treffer.body, { status: treffer.status, statusText: treffer.statusText, headers: kopf });
    }
    if (anfrage.mode === 'navigate') {
      const start = await caches.match('/eingabe');
      if (start) return start;
    }
    throw fehler;
  }
}

/** Statische Dateien: sofort aus dem Cache, im Hintergrund aktualisieren. */
async function staleWhileRevalidate(anfrage) {
  const cache = await caches.open(CACHE);
  const treffer = await cache.match(anfrage);
  const netz = fetch(anfrage)
    .then((antwort) => {
      if (antwort.ok) cache.put(anfrage, antwort.clone());
      return antwort;
    })
    .catch(() => treffer);
  return treffer || netz;
}
