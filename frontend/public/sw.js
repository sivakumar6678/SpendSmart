/* SpendSmart service worker (Phase 6, bounded).
 *
 * - App shell: precache /, /index.html, manifest, icons (cache-first for
 *   same-origin static assets).
 * - Navigations: network-first, cached shell fallback (offline launch).
 * - Reads: network-first for whitelisted GET /api endpoints; cached
 *   response served only when the network fails (offline viewing).
 * - Writes: NEVER cached here. Offline creates go through the
 *   IndexedDB queue (offlineQueue.js) with idempotency keys.
 * - Auth/session endpoints are never cached.
 */
const SHELL_CACHE = 'spendsmart-shell-v2';
const DATA_CACHE = 'spendsmart-data-v2';
const SHELL_ASSETS = ['/', '/index.html', '/manifest.webmanifest', '/vite.svg'];
const READ_PATHS = [
  '/api/overview',
  '/api/analytics',
  '/api/accounts',
  '/api/transactions/filter',
  '/api/incomes/filter',
  '/api/budgets',
  '/api/saving-goals',
  '/api/credit-cards',
  '/api/loans',
  '/api/history',
  '/api/calendar',
];

self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(SHELL_CACHE).then(cache => cache.addAll(SHELL_ASSETS))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(keys => Promise.all(
      keys.filter(k => k !== SHELL_CACHE && k !== DATA_CACHE).map(k => caches.delete(k))
    )).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const { request } = event;
  const url = new URL(request.url);

  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request).then(response => {
        const copy = response.clone();
        caches.open(SHELL_CACHE).then(cache => cache.put('/index.html', copy));
        return response;
      }).catch(() => caches.match('/index.html'))
    );
    return;
  }

  if (request.method !== 'GET') return; // writes pass through (queue handles offline)

  // Vite development modules are unhashed and must never come from a stale
  // cache. Production hashed assets continue through the shell cache.
  if (url.hostname === 'localhost' || url.hostname === '127.0.0.1') {
    if (url.pathname.startsWith('/src/') || url.pathname.startsWith('/@vite/')
        || url.pathname.startsWith('/node_modules/') || url.pathname === '/@react-refresh') {
      event.respondWith(fetch(request));
      return;
    }
  }

  if (READ_PATHS.some(p => url.pathname.startsWith(p))) {
    event.respondWith(
      fetch(request).then(response => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(DATA_CACHE).then(cache => cache.put(request, copy));
        }
        return response;
      }).catch(() => caches.match(request))
    );
    return;
  }

  if (url.origin === self.location.origin) {
    event.respondWith(
      caches.match(request).then(cached => cached || fetch(request).then(response => {
        const copy = response.clone();
        caches.open(SHELL_CACHE).then(cache => cache.put(request, copy));
        return response;
      }))
    );
  }
});

self.addEventListener('message', event => {
  if (event.data && event.data.type === 'SKIP_WAITING') self.skipWaiting();
});
