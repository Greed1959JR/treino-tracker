/* Treino Tracker - Service Worker (básico)
   Obs: como este SW fica em /static/js/, o escopo padrão é /static/.
   Ainda assim, ele melhora cache de assets e evita "piscadas" de rede.
*/
// Bump this when changing any cached asset (ex: CSS fixes for dark mode)
const CACHE_NAME = 'tt-static-v2';
const ASSETS = [
  '/static/css/style.css',
  '/static/js/theme.js',
  '/static/js/password_toggle.js',
  '/static/js/prefetch.js',
  '/static/js/notifications.js',
  '/static/img/logo_tt_nav.png',
  '/static/img/logo_tt_transparent.png'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(ASSETS)).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(
      keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))
    )).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  // Só GET
  if (req.method !== 'GET') return;

  // Estratégia: cache-first para assets estáticos; network-first para o resto
  const url = new URL(req.url);

  const isStatic = url.pathname.startsWith('/static/');
  if (isStatic) {
    event.respondWith(
      caches.match(req).then((cached) => cached || fetch(req).then((res) => {
        const copy = res.clone();
        caches.open(CACHE_NAME).then((cache) => cache.put(req, copy));
        return res;
      }).catch(() => cached))
    );
    return;
  }

  event.respondWith(
    fetch(req).then((res) => res).catch(() => caches.match(req))
  );
});
