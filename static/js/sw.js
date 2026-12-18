/* Treino Tracker — Service Worker
   Versão: premium-cache-v1
   - Cache de assets estáticos (CSS/JS/ícones)
   - Estratégia Stale-While-Revalidate para melhor “cara de app”
   Importante: este SW deve ser registrado como /sw.js com scope '/'
*/
const CACHE_NAME = 'tt-static-v19';
// Cópias das telas principais para abrir sem internet (academia sem sinal).
// Só são usadas quando a rede falha; apagadas ao sair da conta e a cada versão nova do app.
const PAGES_CACHE = 'tt-pages-v19';
const PAGES_MAX = 12;
const PAGINAS_OFFLINE = [/^\/$/, /^\/menu$/, /^\/ver_treinos$/, /^\/sessao\/[\w-]+$/, /^\/treino\/[\w-]+$/];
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
      Promise.all(keys.map((k) => (k === CACHE_NAME || k === PAGES_CACHE ? null : caches.delete(k))))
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

  // Saiu da conta ou vai entrar com outra: apaga as cópias das telas (outra pessoa pode usar o celular)
  if (req.mode === 'navigate' && ['/logout', '/login', '/cadastro'].includes(url.pathname)) {
    event.waitUntil(caches.delete(PAGES_CACHE));
    return;
  }

  // Navegação: rede primeiro; sem internet, a última cópia daquela tela
  if (req.mode === 'navigate') {
    const guardavel = url.origin === self.location.origin && PAGINAS_OFFLINE.some((r) => r.test(url.pathname));
    event.respondWith((async () => {
      try {
        const resp = await fetch(req);
        const cc = resp.headers.get('Cache-Control') || '';
        // só guarda tela normal (não redirecionamento para login, nem erro)
        if (guardavel && resp.ok && !resp.redirected && !/no-store/.test(cc)) {
          const copia = resp.clone();
          event.waitUntil((async () => {
            const cache = await caches.open(PAGES_CACHE);
            await cache.put(req.url, copia);
            const chaves = await cache.keys();
            for (let i = 0; i < chaves.length - PAGES_MAX; i++) await cache.delete(chaves[i]);
          })());
        }
        return resp;
      } catch (_) {
        const pages = await caches.open(PAGES_CACHE);
        const salva = (await pages.match(req.url)) || (await pages.match(url.origin + '/menu'));
        if (salva) return salva;
        const cache = await caches.open(CACHE_NAME);
        return (await cache.match('/')) || (await cache.match('/login')) || paginaOffline();
      }
    })());
  }
});

function paginaOffline() {
  const html = '<!doctype html><html lang="pt-br"><head><meta charset="utf-8">' +
    '<meta name="viewport" content="width=device-width,initial-scale=1"><title>Sem internet</title>' +
    '<style>body{font-family:system-ui,sans-serif;display:flex;min-height:100vh;align-items:center;justify-content:center;' +
    'margin:0;background:#f6f3fb;color:#1d1a24;text-align:center;padding:24px}b{font-size:20px}' +
    'button{margin-top:16px;border:0;border-radius:12px;padding:12px 20px;background:#7b2cbf;color:#fff;font-weight:700}</style>' +
    '</head><body><div><b>Sem internet</b><p>Abra esta tela uma vez com internet para ela funcionar offline.</p>' +
    '<button onclick="location.reload()">Tentar de novo</button></div></body></html>';
  return new Response(html, { headers: { 'Content-Type': 'text/html; charset=utf-8' } });
}

// ===== Notificações push (ex.: "Descanso acabou") =====
self.addEventListener('push', (event) => {
  let d = {};
  try { d = event.data ? event.data.json() : {}; } catch (_) { d = { body: event.data && event.data.text() }; }
  const title = d.title || 'Treino Tracker';
  event.waitUntil(self.registration.showNotification(title, {
    body: d.body || '',
    tag: d.tag || 'tt',
    renotify: true,
    vibrate: [200, 100, 200],
    icon: '/static/img/logo_tt_appicon.png',
    badge: '/static/img/logo_tt_maskable.png',
    data: { url: d.url || '/' }
  }));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || '/';
  event.waitUntil((async () => {
    const lista = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    // volta para a aba do app que já está aberta (ex.: treino em andamento)
    for (const c of lista) {
      if (new URL(c.url).origin === self.location.origin && 'focus' in c) return c.focus();
    }
    return self.clients.openWindow(url);
  })());
});
