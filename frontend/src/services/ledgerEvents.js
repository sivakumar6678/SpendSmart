// Only committed financial mutations invalidate balances. Read-like POSTs
// (analysis, forecasts, previews) must never cause a refresh loop.
const resources = new Set([
  'accounts', 'account-transfers', 'adjustments', 'savings-pockets', 'credit-cards', 'loans',
  'add-income', 'add-expense', 'incomes', 'transactions', 'entry-changes', 'budgets',
  'saving-goals', 'income-allocations', 'allocation-templates', 'planned-expenses',
  'schedules', 'categories', 'tags', 'update-profile', 'preferences',
]);

export function changesLedger(method, endpoint) {
  if (!['POST', 'PUT', 'PATCH', 'DELETE'].includes(method.toUpperCase())) return false;
  const path = endpoint.split('?')[0];
  if (path.endsWith('/preview') || path === '/schedules/process-due') return false;
  return resources.has(path.split('/')[1]) || ['/imports/confirm', '/backup/restore'].includes(path);
}

export function publishChange() {
  window.dispatchEvent(new Event('spendsmart:changed'));
}

// Only send a refresh signal to other tabs for this user. No records or
// session tokens are sent through the channel.
export function subscribeToChanges(owner, refresh) {
  const channel = typeof BroadcastChannel === 'function' && owner
    ? new BroadcastChannel('spendsmart-ledger-' + owner) : null;
  let timer;
  const schedule = () => {
    clearTimeout(timer);
    timer = setTimeout(refresh, 60);
  };
  const local = () => {
    schedule();
    channel?.postMessage('refresh');
  };
  if (channel) channel.onmessage = schedule;
  window.addEventListener('spendsmart:changed', local);
  window.addEventListener('online', schedule);
  return () => {
    clearTimeout(timer);
    channel?.close();
    window.removeEventListener('spendsmart:changed', local);
    window.removeEventListener('online', schedule);
  };
}
