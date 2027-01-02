// Phase 6 (bounded): IndexedDB queue for offline income/expense creates.
// Each queued item carries a client-generated idempotency key; the server
// stores a receipt (IdempotencyKey) so replay after a lost response
// returns the original entry instead of duplicating it. Conflicts
// (non-2xx that isn't a replay) stay failed for manual correction.

const DB_NAME = 'spendsmart-offline';
const STORE = 'pending-creates';
let queueOwner = null;
let syncing = false;

export function setQueueOwner(userId) {
  queueOwner = userId == null ? null : String(userId);
}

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
    tx.oncomplete = () => { db.close(); resolve(result); };
    tx.onerror = () => { db.close(); reject(tx.error); };
    tx.onabort = () => { db.close(); reject(tx.error); };
  });
}

export function newIdempotencyKey() {
  if (window.crypto?.randomUUID) return window.crypto.randomUUID();
  return `idem-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

export async function queueCreate(kind, payload) {
  if (!queueOwner) throw new Error('Sign in before saving offline entries.');
  if (!['income', 'expense'].includes(kind)) throw new Error('Unsupported offline entry type');
  const item = {
    ownerId: queueOwner,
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
  const owner = queueOwner;
  if (!owner) return [];
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const request = db.transaction(STORE, 'readonly').objectStore(STORE).getAll();
    request.onsuccess = () => {
      db.close();
      resolve((request.result || []).filter(item => item.ownerId === owner));
    };
    request.onerror = () => { db.close(); reject(request.error); };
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
  if (syncing || !queueOwner) return [];
  syncing = true;
  const owner = queueOwner;
  const results = [];
  try {
    const items = (await listQueued()).filter(i => ['pending', 'failed'].includes(i.state));
    for (const item of items) {
      if (queueOwner !== owner) break;
      try {
        await post(item.kind === 'income' ? '/add-income' : '/add-expense', {
          ...item.payload,
          idempotencyKey: item.key,
          expectedUserId: owner,
        });
        await removeQueued(item.key);
        results.push({ key: item.key, status: 'synced' });
      } catch (error) {
        const transient = !error.status || error.status >= 500 || [401, 423, 429].includes(error.status);
        await updateQueued(item.key, { state: transient ? 'pending' : 'failed', error: String(error?.message || error) });
        results.push({ key: item.key, status: 'failed', error: String(error?.message || error) });
        if (transient) break;
      }
    }
    return results;
  } finally { syncing = false; }
}

export function isOnline() {
  return navigator.onLine !== false;
}

export async function createWithOfflineFallback(kind, payload, post) {
  const owner = queueOwner;
  if (!owner) throw new Error('Sign in before saving entries.');
  const ownedPayload = { ...payload, expectedUserId: owner };
  if (isOnline()) {
    try {
      await post(ownedPayload);
      return false;
    } catch (error) {
      // HTTP validation failures must stay visible. A fetch network error
      // can mean the response was lost after commit: retain the same key.
      if (!(error instanceof TypeError) || error.status) throw error;
    }
  }
  if (queueOwner !== owner) throw new Error('Your session changed. Sign in to the original account before retrying.');
  await queueCreate(kind, ownedPayload);
  return true;
}
