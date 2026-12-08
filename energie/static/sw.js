/* Abschalter für den Service Worker der Version 1 (lag hier mit Scope /static/).
   Neue Seiten registrieren /sw.js; dieser hier räumt alte Installationen auf. */
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (ereignis) => {
  ereignis.waitUntil(
    caches.keys()
      .then((namen) => Promise.all(namen.filter((n) => n.startsWith('energiedashboard-')).map((n) => caches.delete(n))))
      .then(() => self.registration.unregister()),
  );
});
