import RecordList from './RecordList';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Alert, Button, FormControlLabel, MenuItem, Stack, Switch, TextField, Typography,
} from '@mui/material';
import { apiService } from '../../services/api';
import { pinConfigured, setPin, clearPin } from '../../pinLock';

// Phase 6 (bounded): server preferences, device sessions, backup/restore,
// CSV import. Browser push and XLSX remain deferred (documented).
export default function EcosystemSettings() {
  const [prefs, setPrefs] = useState(null);
  const [sessions, setSessions] = useState([]);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [pinValue, setPinValue] = useState('');
  const [restoreFile, setRestoreFile] = useState(null);
  const [importFile, setImportFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const restoreInput = useRef(null);
  const importInput = useRef(null);

  const load = useCallback(async () => {
    try {
      const [p, s] = await Promise.all([
        apiService.get('/preferences'),
        apiService.collection('/sessions', 'sessions'),
      ]);
      setPrefs(p);
      setSessions(s.sessions || []);
      setError('');
    } catch (e) {
      setError(e.message);
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  const savePrefs = async patch => {
    setError(''); setMessage('');
    try {
      setPrefs(await apiService.put('/preferences', patch));
      setMessage('Preferences saved.');
    } catch (e) { setError(e.message); }
  };

  const revoke = async jti => {
    setError('');
    try {
      await apiService.delete(`/sessions/${jti}`);
      await load();
    } catch (e) { setError(e.message); }
  };

  const downloadBackup = () => {
    // Anchor download through the authenticated fetch path is complex;
    // open the endpoint in a new tab (cookie auth applies).
    window.open(`${apiService.baseURL}/backup/export`, '_blank');
  };

  const doRestore = async () => {
    setError(''); setMessage('');
    if (!restoreFile) { setError('Choose a backup file first.'); return; }
    try {
      const text = await restoreFile.text();
      const payload = JSON.parse(text);
      const result = await apiService.request('/backup/restore', {
        method: 'POST',
        headers: { 'X-Backup-Confirmed': 'download-first', 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      }).then(r => r.json());
      if (!result || result.error) throw new Error(result?.error || 'Restore failed');
      setMessage('Backup restored. Your workspace is refreshing.');
      await load();
    } catch (e) { setError(e.message); }
  };

  const doPreview = async () => {
    setError(''); setPreview(null);
    if (!importFile) { setError('Choose a CSV file first.'); return; }
    try {
      const form = new FormData();
      form.append('file', importFile);
      const response = await apiService.request('/imports/preview', { method: 'POST', body: form });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Preview failed');
      setPreview(data);
    } catch (e) { setError(e.message); }
  };

  const doConfirmImport = async () => {
    setError(''); setMessage('');
    try {
      const newRows = (preview?.rows || []).filter(r => r.status === 'new').map(r => r.row);
      const result = await apiService.post('/imports/confirm', { rows: newRows });
      setMessage(
        `Imported ${result.inserted?.expense || 0} expenses and ${result.inserted?.income || 0} incomes; `
        + `skipped ${result.skippedDuplicates || 0} duplicates.`);
      setPreview(null);
    } catch (e) { setError(e.message); }
  };

  if (!prefs) return <Typography variant="body2">{error || 'Loading…'}</Typography>;

  return (
    <Stack spacing={3} sx={{ mt: 3 }}>
      {error && <Alert severity="error">{error}</Alert>}
      {message && <Alert severity="success">{message}</Alert>}

      <section className="ledger-panel">
        <h2>Preferences</h2>
        <Stack spacing={2} sx={{ maxWidth: 420 }}>
          <TextField select label="Theme" value={prefs.theme}
            onChange={e => savePrefs({ theme: e.target.value })}>
            <MenuItem value="light">Light</MenuItem>
            <MenuItem value="dark">Dark</MenuItem>
          </TextField>
          <TextField label="Currency label (display only)" value={prefs.currency}
            onChange={e => setPrefs(p => ({ ...p, currency: e.target.value }))}
            onBlur={() => savePrefs({ currency: prefs.currency })}
            helperText="Amounts stay in INR; this only changes the displayed symbol." />
          <TextField label="Salary day (1–28, blank = unset)" type="number"
            value={prefs.salaryDay ?? ''}
            onChange={e => setPrefs(p => ({ ...p, salaryDay: e.target.value === '' ? null : Number(e.target.value) }))}
            onBlur={() => savePrefs({ salaryDay: prefs.salaryDay })}
            inputProps={{ min: 1, max: 28 }} />
          <FormControlLabel label="Privacy mode: hide all amounts by default"
            control={<Switch checked={prefs.privacyAllAmounts}
              onChange={e => savePrefs({ privacyAllAmounts: e.target.checked })} />} />
        </Stack>
      </section>

      <section className="ledger-panel">
        <h2>App PIN lock (this browser)</h2>
        {pinConfigured() ? (
          <Button variant="outlined" onClick={() => { clearPin(); setMessage('PIN removed for this browser.'); }}>
            Remove PIN
          </Button>
        ) : (
          <Stack direction="row" spacing={1}>
            <TextField label="New PIN (4–12 digits)" type="password" inputMode="numeric"
              value={pinValue} onChange={e => setPinValue(e.target.value)} />
            <Button variant="contained" onClick={async () => {
              try { await setPin(pinValue); setMessage('PIN set for this browser.'); setPinValue(''); }
              catch (e) { setError(e.message); }
            }}>Set PIN</Button>
          </Stack>
        )}
      </section>

      <section className="ledger-panel">
        <h2>Sessions</h2>
        {!sessions.length && <Typography variant="body2">No recorded sessions.</Typography>}
        <RecordList rows={sessions} label='sessions' text={s => [s.userAgent, s.ipAddress]} date={s => s.createdAt} group={s => s.current ? 'This session' : 'Other sessions'}>{page => page.map(s => (
          <div className="ledger-row" key={s.jti}>
            <span>
              <strong>{s.current ? 'This session' : 'Other session'}</strong>
              <small>{[s.ipAddress, s.userAgent, s.createdAt].filter(Boolean).join(' · ')}</small>
            </span>
            <strong>{s.revoked ? 'Revoked' : s.expired ? 'Expired' : 'Active'}</strong>
            {!s.current && !s.revoked && (
              <Button size="small" onClick={() => revoke(s.jti)}>Revoke</Button>
            )}
          </div>
        ))}</RecordList>
      </section>

      <section className="ledger-panel">
        <h2>Backup &amp; restore</h2>
        <Stack spacing={1}>
          <Button variant="contained" onClick={downloadBackup}>Download backup (JSON)</Button>
          <Typography variant="body2" color="text.secondary">
            Download a fresh backup before restoring. Restore replaces only your records
            after full validation; your sign-in is preserved.
          </Typography>
          <input ref={restoreInput} type="file" accept="application/json,.json" hidden
            onChange={e => setRestoreFile(e.target.files?.[0] || null)} />
          <Button variant="outlined" onClick={() => restoreInput.current?.click()}>
            {restoreFile ? restoreFile.name : 'Choose backup file'}
          </Button>
          <Button variant="contained" color="warning" disabled={!restoreFile} onClick={doRestore}>
            Restore backup (replaces my records)
          </Button>
        </Stack>
      </section>

      <section className="ledger-panel">
        <h2>Import CSV</h2>
        <Stack spacing={1}>
          <Typography variant="body2" color="text.secondary">
            Columns: date, kind (expense|income), category, amount, payment_method, notes, account_name.
            Preview shows row errors and duplicates; nothing is written until you confirm.
          </Typography>
          <input ref={importInput} type="file" accept=".csv,text/csv" hidden
            onChange={e => { setPreview(null); setImportFile(e.target.files?.[0] || null); }} />
          <Button variant="outlined" onClick={() => importInput.current?.click()}>
            {importFile ? importFile.name : 'Choose CSV file'}
          </Button>
          <Button variant="contained" disabled={!importFile} onClick={doPreview}>Preview import</Button>
          {preview && (
            <Stack spacing={1}>
              <Typography variant="body2">
                New: {preview.counts?.new ?? 0} · Duplicates: {preview.counts?.duplicate ?? 0} · Errors: {preview.counts?.error ?? 0}
              </Typography>
              <RecordList rows={preview.rows} label='import rows' text={r => [String(r.line), r.row?.category, r.row?.kind, r.error]} date={r => r.row?.date} group={r => r.status}>{page => page.map(r => (
                <Typography key={r.line} variant="caption" color={r.status === 'error' ? 'error' : 'text.secondary'}>
                  Line {r.line} · {r.status} {r.row && [r.row.date, r.row.kind, r.row.category, r.row.amount].join(' · ')}{r.error ? ` — ${r.error}` : ''}
                </Typography>
              ))}</RecordList>
              <Button variant="contained" disabled={!preview.counts?.new} onClick={doConfirmImport}>
                Confirm import ({preview.counts?.new ?? 0} new rows)
              </Button>
            </Stack>
          )}
        </Stack>
      </section>
    </Stack>
  );
}
