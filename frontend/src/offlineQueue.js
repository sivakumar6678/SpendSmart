// Phase 6 (bounded): IndexedDB queue for offline income/expense creates.
// Each queued item carries a client-generated idempotency key; the server
// stores a receipt (IdempotencyKey) so replay after a lost response
// returns the original entry instead of duplicating it. Conflicts
// (non-2xx that isn't a replay) stay failed for manual correction.

const DB_NAME = 'spendsmart-offline';
const STORE = 'pending-creates';

function openDb() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, 1);
    request.onupgradeneeded = () => {
      const db = request.result;
      if (!db.objectStoreNames.contains(STORE)) {
        db.createObjectStore(STORE, { keyPath: 'key' });
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function withStore(mode, fn) {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, mode);
    const store = tx.objectStore(STORE);
    const result = fn(store);
    tx.oncomplete = () => resolve(result);
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error);
  });
}

export function newIdempotencyKey() {
  if (window.crypto?.randomUUID) return window.crypto.randomUUID();
  return `idem-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

export async function queueCreate(kind, payload) {
  const item = {
    key: payload.idempotencyKey || newIdempotencyKey(),
    kind, // 'income' | 'expense'
    payload: { ...payload },
    state: 'pending', // pending | failed | synced
    error: null,
    queuedAt: new Date().toISOString(),
  };
  await withStore('readwrite', store => { store.put(item); });
  return item;
}

export async function listQueued() {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const request = db.transaction(STORE, 'readonly').objectStore(STORE).getAll();
    request.onsuccess = () => resolve(request.result || []);
    request.onerror = () => reject(request.error);
  });
}

export async function updateQueued(key, patch) {
  const items = await listQueued();
  const item = items.find(i => i.key === key);
  if (!item) return;
  await withStore('readwrite', store => { store.put({ ...item, ...patch }); });
}

export async function removeQueued(key) {
  await withStore('readwrite', store => { store.delete(key); });
}

// Sync: POST each pending create with its idempotency key. A 200 with
// idempotentReplay also counts as synced (server already has it).
export async function syncQueued(post) {
  const items = (await listQueued()).filter(i => i.state === 'pending');
  const results = [];
  for (const item of items) {
    try {
      const response = await post(item.kind === 'income' ? '/add-income' : '/add-expense', {
        ...item.payload,
        idempotencyKey: item.key,
      });
      void response;
      await updateQueued(item.key, { state: 'synced' });
      await removeQueued(item.key);
      results.push({ key: item.key, status: 'synced' });
    } catch (error) {
      await updateQueued(item.key, { state: 'failed', error: String(error?.message || error) });
      results.push({ key: item.key, status: 'failed', error: String(error?.message || error) });
    }
  }
  return results;
}

export function isOnline() {
  return navigator.onLine !== false;
}
