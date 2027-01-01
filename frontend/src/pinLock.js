// Phase 6 (bounded): browser PIN lock — a local convenience gate only.
// It is NOT a credential: the HttpOnly session cookie remains the auth
// boundary. The verifier is SHA-256(salt + PIN) with a random salt in
// this browser's localStorage; clearing site data
// removes it. Anyone with devtools + storage access can bypass it —
// it protects against casual shoulder-surfing, nothing more.
// Logging out and logging back in preserves this browser PIN. The explicit
// Settings "Remove PIN" action and PIN reset are the only PIN-removal paths.

const KEY = 'spendsmart-pin-verifier';

function readVerifier() {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

async function sha256Hex(text) {
  const bytes = new TextEncoder().encode(text);
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  return [...new Uint8Array(digest)].map(b => b.toString(16).padStart(2, '0')).join('');
}

export function pinConfigured() {
  return readVerifier() !== null;
}

export async function setPin(pin) {
  if (typeof pin !== 'string' || pin.length < 4 || pin.length > 12 || !/^\d+$/.test(pin)) {
    throw new Error('PIN must be 4–12 digits');
  }
  const salt = [...crypto.getRandomValues(new Uint8Array(16))]
    .map(b => b.toString(16).padStart(2, '0')).join('');
  const verifier = await sha256Hex(`${salt}:${pin}`);
  localStorage.setItem(KEY, JSON.stringify({ salt, verifier }));
  window.dispatchEvent(new Event('spendsmart:pin-changed'));
}

export async function verifyPin(pin) {
  const stored = readVerifier();
  if (!stored) return false;
  const candidate = await sha256Hex(`${stored.salt}:${pin}`);
  return candidate === stored.verifier;
}

export function clearPin() {
  try { localStorage.removeItem(KEY); } catch { /* best-effort */ }
  clearUnlock();
  window.dispatchEvent(new Event('spendsmart:pin-changed'));
}

export const INACTIVITY_TIMEOUT_MS = 5 * 60 * 1000;
const UNLOCK_KEY = 'spendsmart-pin-unlocked';

export function clearUnlock() {
  try { sessionStorage.removeItem(UNLOCK_KEY); } catch { /* Storage disabled */ }
}

export function markPinUnlocked(sessionId) {
  try {
    sessionStorage.setItem(UNLOCK_KEY, JSON.stringify({
      sessionId, salt: readVerifier()?.salt, expires: Date.now() + INACTIVITY_TIMEOUT_MS,
    }));
  } catch { /* Keep the active page usable when storage is disabled. */ }
}

export function isPinUnlocked(sessionId) {
  try {
    const entry = JSON.parse(sessionStorage.getItem(UNLOCK_KEY));
    return Boolean(sessionId && entry?.sessionId === sessionId &&
      entry.salt === readVerifier()?.salt && entry.expires > Date.now());
  } catch { return false; }
}
