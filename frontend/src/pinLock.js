// Read-only compatibility for pre-v2.2 browser PINs. All new PINs use the server.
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
