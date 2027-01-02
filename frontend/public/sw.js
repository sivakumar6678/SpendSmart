/* Public app shell only. Financial and authentication responses must
 * never enter the shared Cache API. Offline creates use IndexedDB. */
const SHELL_CACHE = 'spendsmart-shell-v3';
const SHELL_ASSETS = ['/', '/index.html', '/manifest.webmanifest', '/spendsmart-logo.png', '/icon-192.png', '/icon-512.png',
  '/maskable-512.png', '/apple-touch-icon.png' /* BUILD_ASSETS */];

self.addEventListener('install', event => {
  event.waitUntil(caches.open(SHELL_CACHE)
    .then(cache => cache.addAll(SHELL_ASSETS)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(
    keys.filter(key => key.startsWith('spendsmart-') && key !== SHELL_CACHE)
      .map(key => caches.delete(key))
  )).then(() => self.clients.claim()));
});

self.addEventListener('fetch', event => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== self.location.origin) return;
  if (url.pathname === '/api' || url.pathname.startsWith('/api/')) return;

  if (request.mode === 'navigate' && (['/', '/login', '/dashboard'].includes(url.pathname) || url.pathname.startsWith('/dashboard/'))) {
    event.respondWith(fetch(request).catch(() => caches.match('/index.html')));
    return;
  }
  // The production build inserts its exact public asset list.
  if (url.search || !SHELL_ASSETS.includes(url.pathname)) return;
  event.respondWith(caches.match(request).then(cached => cached || fetch(request)));
});

self.addEventListener('message', event => {
  if (event.data?.type === 'SKIP_WAITING') self.skipWaiting();
});
