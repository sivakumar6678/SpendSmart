import { useCallback, useEffect, useState } from 'react';
import { Alert, Button } from '@mui/material';
import { apiService } from '../../services/api';
import { isOnline, listQueued, syncQueued } from '../../offlineQueue';

// Phase 6: offline queue status + manual/auto sync.
// Pending creates replay with idempotency keys; failures stay visible.
export default function SyncStatus() {
  const [pending, setPending] = useState([]);
  const [syncing, setSyncing] = useState(false);
  const [online, setOnline] = useState(isOnline());

  const refresh = useCallback(async () => {
    try {
      setPending(await listQueued());
    } catch {
      setPending([]);
    }
  }, []);
  useEffect(() => { refresh(); }, [refresh]);

  const runSync = useCallback(async () => {
    if (!isOnline()) return;
    setSyncing(true);
    try {
      await syncQueued((endpoint, data) => apiService.post(endpoint, data));
      await refresh();
    } finally {
      setSyncing(false);
    }
  }, [refresh]);

  useEffect(() => {
    const onOnline = () => { setOnline(true); runSync(); };
    const onOffline = () => setOnline(false);
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    // Custom event dispatched by entry forms after queueing.
    window.addEventListener('spendsmart:queued', refresh);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
      window.removeEventListener('spendsmart:queued', refresh);
    };
  }, [refresh, runSync]);

  if (!pending.length && online) return null;
  const failed = pending.filter(i => i.state === 'failed');
  return (
    <Alert severity={failed.length ? 'warning' : 'info'} sx={{ mb: 2 }}
      action={online && pending.length ? (
        <Button size="small" disabled={syncing} onClick={runSync}>
          {syncing ? 'Syncing…' : 'Sync now'}
        </Button>
      ) : undefined}>
      {!online && 'You are offline. '}
      {pending.length} pending entr{pending.length === 1 ? 'y' : 'ies'}
      {failed.length ? ` (${failed.length} failed — open History to review)` : ''}
      {online && pending.length ? ' — will sync automatically.' : ''}
    </Alert>
  );
}
