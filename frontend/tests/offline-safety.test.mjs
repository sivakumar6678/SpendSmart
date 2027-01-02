import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import vm from 'node:vm';
import { webcrypto } from 'node:crypto';

const workerSource = await readFile(new URL('../public/sw.js', import.meta.url), 'utf8');
function worker() {
  const handlers = {};
  const removed = [];
  vm.runInNewContext(workerSource, {
    URL,
    self: { location: { origin: 'https://spendsmart.test' },
      addEventListener: (name, fn) => { handlers[name] = fn; },
      clients: { claim() {} } },
    caches: { keys: async () => ['spendsmart-data-v2', 'spendsmart-shell-v2', 'spendsmart-shell-v3', 'another-app'],
      delete: async key => { removed.push(key); } },
  });
  return { handlers, removed };
}

test('service worker never intercepts private API, uploads, foreign origins, or writes', () => {
  const { handlers } = worker();
  for (const [path, method, mode] of [
    ['/api/session', 'GET', 'cors'], ['/api/accounts', 'GET', 'navigate'],
    ['/uploads/profile.png', 'GET', 'cors'], ['/api/add-income', 'POST', 'cors'],
    ['https://api.other.test/api/history', 'GET', 'cors'],
  ]) {
    handlers.fetch({ request: { url: new URL(path, 'https://spendsmart.test').href, method, mode },
      respondWith() { assert.fail(`Private request intercepted: ${path}`); } });
  }
});

test('activation removes old private caches without deleting another application cache', async () => {
  const { handlers, removed } = worker();
  let work;
  handlers.activate({ waitUntil(promise) { work = promise; } });
  await work;
  assert.deepEqual(removed.sort(), ['spendsmart-data-v2', 'spendsmart-shell-v2']);
});

// Minimal asynchronous IndexedDB adapter for queue behavior. Browser storage
// compatibility still requires a real-browser acceptance run.
const rows = new Map();
globalThis.window = { crypto: webcrypto };
globalThis.indexedDB = { open() {
  const request = {};
  queueMicrotask(() => {
    request.result = { close() {}, transaction() {
      const tx = { objectStore() { return {
        put(item) { rows.set(item.key, structuredClone(item)); },
        delete(key) { rows.delete(key); },
        getAll() { const read = {}; queueMicrotask(() => {
          read.result = structuredClone([...rows.values()]); read.onsuccess();
        }); return read; },
      }; } };
      setTimeout(() => tx.oncomplete?.(), 0);
      return tx;
    } };
    request.onsuccess();
  });
  return request;
} };
const queue = await import('../src/offlineQueue.js');

test('offline entries are isolated by owner; legacy unowned rows never sync', async () => {
  rows.clear();
  rows.set('legacy', { key: 'legacy', kind: 'expense', state: 'pending' });
  queue.setQueueOwner(null);
  await assert.rejects(queue.queueCreate('expense', {}), /Sign in/);
  queue.setQueueOwner('alice');
  await queue.queueCreate('expense', { amount: '1.00', idempotencyKey: 'alice-entry' });
  queue.setQueueOwner('bob');
  assert.deepEqual(await queue.listQueued(), []);
  await queue.queueCreate('income', { amount: '2.00', idempotencyKey: 'bob-entry' });
  const sent = [];
  await queue.syncQueued(async (endpoint, data) => sent.push({ endpoint, data }));
  assert.equal(sent.length, 1);
  assert.equal(sent[0].data.expectedUserId, 'bob');
  assert.equal(rows.has('alice-entry'), true);
  assert.equal(rows.has('legacy'), true);
});

test('transient failures remain pending and rejected entries can be retried with the same key', async () => {
  rows.clear();
  queue.setQueueOwner('alice');
  await queue.queueCreate('expense', { idempotencyKey: 'retry-me' });
  await queue.syncQueued(async () => { throw new TypeError('Network unavailable'); });
  assert.equal((await queue.listQueued())[0].state, 'pending');
  await queue.syncQueued(async () => { const error = new Error('Capacity conflict'); error.status = 409; throw error; });
  assert.equal((await queue.listQueued())[0].state, 'failed');
  let key;
  await queue.syncQueued(async (_endpoint, data) => { key = data.idempotencyKey; });
  assert.equal(key, 'retry-me');
  assert.equal((await queue.listQueued()).length, 0);
});

test('concurrent sync calls send each pending entry once', async () => {
  rows.clear();
  queue.setQueueOwner('alice');
  await queue.queueCreate('expense', { idempotencyKey: 'once' });
  let sent = 0;
  const post = async () => { sent += 1; };
  await Promise.all([queue.syncQueued(post), queue.syncQueued(post)]);
  assert.equal(sent, 1);
});

test('lost responses queue the original replay key; validation errors never queue', async () => {
  rows.clear();
  queue.setQueueOwner('alice');
  Object.defineProperty(globalThis, 'navigator', { configurable: true, value: { onLine: true } });
  const payload = { amount: '3.00', idempotencyKey: 'lost-response' };
  const queued = await queue.createWithOfflineFallback('expense', payload, async data => {
    assert.equal(data.expectedUserId, 'alice');
    throw new TypeError('Failed to fetch');
  });
  assert.equal(queued, true);
  assert.equal((await queue.listQueued())[0].key, 'lost-response');
  const invalid = new Error('Invalid amount'); invalid.status = 400;
  await assert.rejects(queue.createWithOfflineFallback('expense', { idempotencyKey: 'invalid' }, async () => { throw invalid; }), /Invalid amount/);
  assert.equal(rows.has('invalid'), false);
});

test('a session switch during a lost response cannot reassign the queued entry', async () => {
  rows.clear();
  queue.setQueueOwner('alice');
  await assert.rejects(queue.createWithOfflineFallback('income', { idempotencyKey: 'switch' }, async () => {
    queue.setQueueOwner('bob');
    throw new TypeError('Failed to fetch');
  }), /session changed/);
  assert.equal(rows.size, 0);
});

test('PIN unlock expires and cannot carry over to another login or PIN', async () => {
  const data = new Map();
  globalThis.sessionStorage = globalThis.localStorage = {
    getItem: key => data.get(key) ?? null,
    setItem: (key, value) => data.set(key, value),
    removeItem: key => data.delete(key),
  };
  const pin = await import('../src/pinLock.js');
  const originalNow = Date.now;
  try {
    Date.now = () => 1000;
    data.set('spendsmart-pin-verifier', JSON.stringify({ salt: 'one' }));
    pin.markPinUnlocked('first');
    assert.equal(pin.isPinUnlocked('first'), true);
    assert.equal(pin.isPinUnlocked('second'), false);
    Date.now = () => 1000 + pin.INACTIVITY_TIMEOUT_MS;
    assert.equal(pin.isPinUnlocked('first'), false);
    pin.markPinUnlocked('first');
    data.set('spendsmart-pin-verifier', JSON.stringify({ salt: 'two' }));
    assert.equal(pin.isPinUnlocked('first'), false);
  } finally { Date.now = originalNow; }
});


test('public shell precaches install icons and serves the offline dashboard without saving data', async () => {
  const manifest = JSON.parse(await readFile(new URL('../public/manifest.webmanifest', import.meta.url), 'utf8'));
  assert.equal(manifest.display, 'standalone');
  assert.equal(manifest.start_url, '/dashboard');
  const events = {};
  let assets;
  vm.runInNewContext(workerSource, {
    URL,
    self: { location: { origin: 'https://spendsmart.test' }, skipWaiting() {},
      addEventListener(name, handle) { events[name] = handle; } },
    caches: { open: async () => ({ addAll: files => { assets = files; } }), match: async url => url },
    fetch: async () => { throw new Error('offline'); },
  });
  let work;
  events.install({ waitUntil(promise) { work = promise; } });
  await work;
  assert.ok(!assets.some(path => path.startsWith('/api')));
  assert.ok(manifest.icons.some(icon => icon.purpose === 'maskable'));
  for (const icon of manifest.icons) {
    assert.ok(assets.includes(icon.src));
    const bytes = await readFile(new URL('../public' + icon.src, import.meta.url));
    assert.equal(bytes.readUInt32BE(16) + 'x' + bytes.readUInt32BE(20), icon.sizes);
  }
  events.fetch({ request: { method: 'GET', url: 'https://spendsmart.test/dashboard/planned', mode: 'navigate' },
    respondWith(promise) { work = promise; } });
  assert.equal(await work, '/index.html');
});

test('install prompt is captured early and can only be used once', async () => {
  const original = globalThis.window;
  const handlers = {};
  try {
    globalThis.window = { addEventListener(name, listener) { handlers[name] = listener; }, dispatchEvent() {} };
    const install = await import('../src/install.js');
    let prompts = 0;
    handlers.beforeinstallprompt({ preventDefault() {}, prompt: () => { prompts++; }, userChoice: Promise.resolve({ outcome: 'accepted' }) });
    assert.equal(install.canInstall(), true);
    assert.equal(await install.install(), true);
    assert.equal(await install.install(), false);
    assert.equal(prompts, 1);
    handlers.appinstalled();
    assert.equal(install.standalone(), true);
  } finally { globalThis.window = original; }
});
