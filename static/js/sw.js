/* Treino Tracker — Service Worker
   Versão: premium-cache-v1
   - Cache de assets estáticos (CSS/JS/ícones)
   - Estratégia Stale-While-Revalidate para melhor “cara de app”
   Importante: este SW deve ser registrado como /sw.js com scope '/'
*/
const CACHE_NAME = 'tt-static-v14';
const ASSETS = [
  '/static/css/style.css',
  '/static/css/password_toggle.css',
  '/static/js/theme.js',
  '/static/js/app_ui.js',
  '/static/js/media_lite.js',
  '/static/js/password_toggle.js',
  '/static/js/notifications.js',
  '/static/img/logo_tt_nav.png',
  '/static/img/logo_tt_transparent.png',
  '/static/img/logo_tt_appicon.png',
  '/static/img/logo_tt_maskable.png',
  '/static/img/apple-touch-icon.png',
  '/static/manifest.webmanifest'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(ASSETS))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.map((k) => (k === CACHE_NAME ? null : caches.delete(k))))
    ).then(() => self.clients.claim())
  );
});

// Assets: Stale-While-Revalidate
async function staleWhileRevalidate(request) {
  const cache = await caches.open(CACHE_NAME);
  const cached = await cache.match(request);
  const fetchPromise = fetch(request)
    .then((resp) => {
      // só cacheia respostas OK e same-origin
      if (resp && resp.ok && new URL(request.url).origin === self.location.origin) {
        cache.put(request, resp.clone());
      }
      return resp;
    })
    .catch(() => null);

  return cached || (await fetchPromise) || cached;
}

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);

  // Não cacheia chamadas de API / auth
  if (url.pathname.startsWith('/api') || url.pathname.startsWith('/auth')) return;

  // Arquivos com versão no endereço (style.css?v=...): o navegador cuida sozinho.
  // O endereço muda a cada publicação, então o cache do navegador já basta — e
  // passar pelo SW (clonar + guardar a resposta) deixava o CSS sem aplicar no iPhone.
  if (url.origin === self.location.origin && url.searchParams.has('v')) return;

  // Assets estáticos: SWR
  if (
    url.origin === self.location.origin &&
    (url.pathname.startsWith('/static/') || url.pathname.endsWith('.webmanifest'))
  ) {
    event.respondWith(staleWhileRevalidate(req));
    return;
  }

  // Navegação: Network-first com fallback (evita tela branca em instabilidades)
  if (req.mode === 'navigate') {
    event.respondWith(
      fetch(req)
        .then((resp) => resp)
        .catch(async () => {
          const cache = await caches.open(CACHE_NAME);
          // fallback simples: tenta servir a home (ou login) do cache se existir
          return (await cache.match('/')) || (await cache.match('/login')) || Response.error();
        })
    );
  }
});
