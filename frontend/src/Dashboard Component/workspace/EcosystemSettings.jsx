import InstallApp from './InstallApp';
import RecordList from './RecordList';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Alert, Button, Chip, MenuItem, Switch,
  TextField, Typography,
} from '@mui/material';
import {
  BackupOutlined, CurrencyRupeeOutlined, FileUploadOutlined, LockOutlined,
  DevicesOutlined, TuneOutlined,
} from '@mui/icons-material';
import { apiService } from '../../services/api';
import PinSettings from './PinSettings';

// Phase 6 (bounded): server preferences, device sessions, backup/restore,
// CSV import. Browser push and XLSX remain deferred (documented).
export default function EcosystemSettings() {
  const [prefs, setPrefs] = useState(null);
  const [sessions, setSessions] = useState([]);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [restoreFile, setRestoreFile] = useState(null);
  const [importFile, setImportFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const restoreInput = useRef(null);
  const importInput = useRef(null);
  const [activeSection, setActiveSection] = useState(0);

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
    apiService.download('/backup/export', 'SpendSmart-' + new Date().toISOString().slice(0, 10) + '.json')
      .catch(e => setError(e.message));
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
    <div className="settings-ecosystem">
      {error && <Alert severity="error">{error}</Alert>}
      {message && <Alert severity="success">{message}</Alert>}

      <div className="settings-workspace">
        <aside className="settings-navigation" aria-label="Settings sections">
          <span className="settings-navigation-label">SETTINGS</span>
          {[
            [TuneOutlined, 'Preferences', 'Display & privacy'],
            [LockOutlined, 'Security', 'PIN & access'],
            [DevicesOutlined, 'Sessions', 'Signed-in devices'],
            [BackupOutlined, 'Backup', 'Export & restore'],
            [FileUploadOutlined, 'CSV import', 'Add existing data'],
          ].map(([Icon, label, detail], index) => (
            <button type="button" key={label} className={activeSection === index ? 'active' : ''} onClick={() => setActiveSection(index)}>
              <span className="settings-navigation-icon"><Icon fontSize="small" /></span>
              <span><strong>{label}</strong><small>{detail}</small></span>
            </button>
          ))}
        </aside>
        <div className="settings-content">

      {activeSection === 0 && <InstallApp />}
      {activeSection === 0 && (
        <section className="ledger-panel settings-detail-panel">
          <div className="settings-panel-heading">
            <span className="settings-kicker">DISPLAY AND CYCLE</span>
            <h2>Preferences</h2>
            <p>Personalize the workspace while keeping money values exact.</p>
          </div>
          <div className="settings-preference-grid">
            <TextField select label="Theme" value={prefs.theme} onChange={e => savePrefs({ theme: e.target.value })}>
              <MenuItem value="light">Light</MenuItem>
              <MenuItem value="dark">Dark</MenuItem>
            </TextField>
            <TextField label="Currency label" value={prefs.currency}
              onChange={e => setPrefs(p => ({ ...p, currency: e.target.value }))}
              onBlur={() => savePrefs({ currency: prefs.currency })}
              helperText="Display only; amounts remain in INR." />
            <TextField label="Salary day" type="number"
              value={prefs.salaryDay ?? ''} inputProps={{ min: 1, max: 28 }}
              onChange={e => setPrefs(p => ({ ...p, salaryDay: e.target.value === '' ? null : Number(e.target.value) }))}
              onBlur={() => savePrefs({ salaryDay: prefs.salaryDay })}
              helperText="Day 1–28, or blank for unset." />
          </div>
          <div className="settings-privacy-row">
            <span className="settings-feature-icon"><CurrencyRupeeOutlined /></span>
            <span><strong>Privacy mode</strong><small>Hide all amounts by default while this preference is enabled.</small></span>
            <Switch checked={prefs.privacyAllAmounts}
              inputProps={{ 'aria-label': 'Hide all amounts by default' }}
              onChange={e => savePrefs({ privacyAllAmounts: e.target.checked })} />
          </div>
        </section>
      )}

      {activeSection === 1 && (
        <section className="ledger-panel settings-detail-panel">
          <PinSettings />
        </section>
      )}

      {activeSection === 2 && (
        <section className="ledger-panel settings-detail-panel">
          <div className="settings-panel-heading">
            <span className="settings-kicker">ACCOUNT ACCESS</span>
            <h2>Sessions</h2>
            <p>Review devices and revoke access you do not recognize.</p>
          </div>
          {!sessions.length && <Typography variant="body2" color="text.secondary">No recorded sessions.</Typography>}
          {!!sessions.length && (
            <div className="settings-session-summary">
              <span><strong>{sessions.filter(s => s.current || (!s.revoked && !s.expired)).length}</strong><small>Active sign-ins</small></span>
              <span><strong>{sessions.filter(s => s.current).length}</strong><small>Current browser</small></span>
            </div>
          )}
          <div className="settings-session-list">
            {sessions.map(session => (
              <article className="settings-session-card" key={session.jti}>
                <span className="settings-session-device"><DevicesOutlined /></span>
                <div className="settings-session-copy">
                  <div className="settings-session-title">
                    <strong>{session.current ? 'This browser' : 'Signed-in device'}</strong>
                    <Chip size="small" color={session.revoked ? 'default' : session.current ? 'success' : 'primary'}
                      label={session.revoked ? 'Revoked' : session.expired ? 'Expired' : 'Active'} />
                  </div>
                  <small>{session.userAgent || 'Browser information unavailable'}</small>
                  <span>{[session.ipAddress, session.createdAt].filter(Boolean).join(' · ')}</span>
                </div>
                {!session.current && !session.revoked && !session.expired && (
                  <Button size="small" color="error" variant="outlined" onClick={() => revoke(session.jti)}>Revoke</Button>
                )}
              </article>
            ))}
          </div>
        </section>
      )}

      {activeSection === 3 && (
        <section className="ledger-panel settings-detail-panel">
          <div className="settings-panel-heading">
            <span className="settings-kicker">RECOVERY</span>
            <h2>Backup and restore</h2>
            <p>Download a private JSON copy before any restore operation.</p>
          </div>
          <div className="settings-action-grid">
            <article>
              <span className="settings-feature-icon"><BackupOutlined /></span>
              <h3>Download backup</h3>
              <p>Create a fresh copy of your records and settings.</p>
              <Button variant="contained" onClick={downloadBackup}>Download JSON</Button>
            </article>
            <article className="settings-danger-card">
              <span className="settings-feature-icon"><BackupOutlined /></span>
              <h3>Restore backup</h3>
              <p>Restore replaces matching records after validation. Sign-in is preserved.</p>
              <input ref={restoreInput} type="file" accept="application/json,.json" hidden
                onChange={e => setRestoreFile(e.target.files?.[0] || null)} />
              <div className="settings-action-buttons">
                <Button variant="outlined" onClick={() => restoreInput.current?.click()}>{restoreFile ? restoreFile.name : 'Choose backup'}</Button>
                <Button variant="contained" color="warning" disabled={!restoreFile} onClick={doRestore}>Restore</Button>
              </div>
            </article>
          </div>
        </section>
      )}

      {activeSection === 4 && (
        <section className="ledger-panel settings-detail-panel">
          <div className="settings-panel-heading">
            <span className="settings-kicker">EXTERNAL DATA</span>
            <h2>Import CSV</h2>
            <p>Preview all rows first; nothing is written until you confirm.</p>
          </div>
          <Typography variant="body2" className="settings-code-help">
            Required columns: date, kind (expense|income), category, amount, payment_method, notes, account_name.
          </Typography>
          <div className="settings-import-actions">
            <input ref={importInput} type="file" accept=".csv,text/csv" hidden
              onChange={e => { setPreview(null); setImportFile(e.target.files?.[0] || null); }} />
            <Button variant="outlined" startIcon={<FileUploadOutlined />} onClick={() => importInput.current?.click()}>
              {importFile ? importFile.name : 'Choose CSV file'}
            </Button>
            <Button variant="contained" disabled={!importFile} onClick={doPreview}>Preview import</Button>
          </div>
          {preview && (
            <div className="settings-preview">
              <div className="settings-preview-counts">
                <Chip color="success" label={`New ${preview.counts?.new ?? 0}`} />
                <Chip label={`Duplicates ${preview.counts?.duplicate ?? 0}`} />
                <Chip color="error" label={`Errors ${preview.counts?.error ?? 0}`} />
              </div>
              <RecordList rows={preview.rows} label='import rows' text={r => [String(r.line), r.row?.category, r.row?.kind, r.error]} date={r => r.row?.date} group={r => r.status}>{page => page.map(r => (
                <Typography key={r.line} variant="caption" color={r.status === 'error' ? 'error' : 'text.secondary'}>
                  Line {r.line} · {r.status} {r.row && [r.row.date, r.row.kind, r.row.category, r.row.amount].join(' · ')}{r.error ? ` — ${r.error}` : ''}
                </Typography>
              ))}</RecordList>
              <Button variant="contained" disabled={!preview.counts?.new} onClick={doConfirmImport}>
                Confirm import ({preview.counts?.new ?? 0} new rows)
              </Button>
            </div>
          )}
        </section>
      )}
        </div>
      </div>
    </div>
  );
}
