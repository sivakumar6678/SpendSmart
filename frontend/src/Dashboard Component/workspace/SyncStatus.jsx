import RecordList from './RecordList';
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
  const [error, setError] = useState('');

  const refresh = useCallback(async () => {
    try {
      setPending(await listQueued());
    } catch {
      setError('Could not read offline entries. Check browser storage access.');
    }
  }, []);
  useEffect(() => { refresh(); }, [refresh]);

  const runSync = useCallback(async () => {
    if (!isOnline()) return;
    setSyncing(true);
    setError('');
    try {
      await syncQueued((endpoint, data) => apiService.post(endpoint, data));
      await refresh();
    } catch (failure) {
      setError(failure.message || 'Could not synchronize offline entries.');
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

  if (!pending.length && online && !error) return null;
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
      {failed.length ? ` (${failed.length} failed — use Sync now to retry)` : ''}
      <RecordList label="pending entries" rows={pending} text={item => [item.kind, item.state, item.error]}
        group={item => item.state} date={item => item.queuedAt}>
        {page => page.map(item => <div key={item.key}>{item.kind} · {item.queuedAt.slice(0, 10)} · {item.error || item.state}</div>)}
      </RecordList>
      {error && <div>{error}</div>}
      {online && pending.length ? ' — use Sync now or reconnect to synchronize.' : ''}
    </Alert>
  );
}
