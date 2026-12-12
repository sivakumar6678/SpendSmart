import { useCallback, useEffect, useState } from 'react';
import {
  Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, TextField,
} from '@mui/material';
import { Add, DeleteOutlined, EditOutlined } from '@mui/icons-material';
import { apiService } from '../../services/api';
import { money } from './ledger';
import { localDate } from './ledger';
import AccountSelect from './AccountSelect';
import EmptyState from '../components/common/EmptyState';
import LoadingIndicator from '../components/common/LoadingIndicator';
import ConfirmDialog from '../components/common/ConfirmDialog';
import { expenseCategories, withCustomOptions } from '../utils/categoryOptions';

// Checkpoint 3.5: planned expenses + financial calendar.
// Plans are forecasts only; Confirm creates one real expense.
const KIND_LABELS = {
  income: 'Income due', expense: 'Expense due', loan: 'Loan EMI',
  card_due: 'Card due', goal: 'Goal deadline', planned: 'Planned',
};

export default function PlannedExpenses() {
  const [plans, setPlans] = useState([]);
  const [calendar, setCalendar] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(null);
  const today = new Date();
  const [month, setMonth] = useState(today.getMonth() + 1);
  const [year, setYear] = useState(today.getFullYear());

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [planData, calendarData] = await Promise.all([
        apiService.get('/planned-expenses?status=planned'),
        apiService.get(`/calendar?month=${month}&year=${year}`),
      ]);
      setPlans(planData.planned || []);
      setCalendar(calendarData);
      setError('');
    } catch (loadError) {
      setError(loadError.message);
    } finally {
      setLoading(false);
    }
  }, [month, year]);

  useEffect(() => { load(); }, [load]);

  const change = event => setForm(old => ({ ...old, [event.target.name]: event.target.value }));

  const save = async event => {
    event.preventDefault();
    setBusy(true);
    setMessage('');
    try {
      if (form.id) await apiService.put(`/planned-expenses/${form.id}`, form);
      else await apiService.post('/planned-expenses', form);
      setForm(null);
      await load();
    } catch (saveError) {
      setMessage(saveError.message);
    } finally {
      setBusy(false);
    }
  };

  const act = async (plan, action) => {
    setMessage('');
    setBusy(true);
    try {
      if (action === 'confirm') await apiService.post(`/planned-expenses/${plan.id}/confirm`, {});
      else if (action === 'cancel') await apiService.post(`/planned-expenses/${plan.id}/cancel`, {});
      else await apiService.delete(`/planned-expenses/${plan.id}`);
      await load();
    } catch (actError) {
      setMessage(actError.message);
    } finally {
      setBusy(false);
      setConfirming(null);
    }
  };

  const daysInMonth = new Date(year, month, 0).getDate();
  const cellFor = day => calendar?.byDay?.[`${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`] || [];

  return <>
    <header className="ledger-heading">
      <div><h1>Planned expenses & calendar</h1><p>Expected purchases and bills, kept separate from real transactions until you confirm them.</p></div>
      <div className="ledger-controls">
        <Button startIcon={<Add />} variant="contained" onClick={() => { setMessage(''); setForm({ title: '', category: 'Food', amount: '', plannedDate: localDate(), accountId: '', notes: '' }); }}>Plan expense</Button>
      </div>
    </header>
    {message && <Alert severity="error" sx={{ mb: 2 }}>{message}</Alert>}
    {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
    {loading ? <LoadingIndicator label="Loading plans…" /> : <>
      <section className="ledger-panel">
        <h2>Upcoming plans</h2>
        {!plans.length && <EmptyState message="No planned expenses. Add an expected purchase or bill to forecast it here." />}
        {plans.map(plan => <div className="ledger-row" key={plan.id}>
          <span><strong>{plan.title}</strong><small>{plan.category} · {plan.plannedDate}{plan.notes ? ` · ${plan.notes}` : ''}</small></span>
          <strong>{money.format(plan.amount)}</strong>
          <div className="ledger-controls">
            <Button size="small" variant="contained" disabled={busy} onClick={() => setConfirming({ plan, action: 'confirm' })}>Confirm</Button>
            <Button size="small" disabled={busy} onClick={() => setConfirming({ plan, action: 'cancel' })}>Cancel plan</Button>
            <Button size="small" startIcon={<EditOutlined />} disabled={busy} onClick={() => { setMessage(''); setForm({ ...plan, accountId: plan.accountId ?? '' }); }}>Edit</Button>
            <Button size="small" color="error" disabled={busy} onClick={() => setConfirming({ plan, action: 'delete' })}><DeleteOutlined /></Button>
          </div>
        </div>)}
      </section>

      <section className="ledger-panel">
        <h2>Financial calendar</h2>
        <div className="ledger-controls" style={{ marginBottom: 12 }}>
          <TextField select size="small" label="Month" value={month} onChange={e => setMonth(Number(e.target.value))}>
            {Array.from({ length: 12 }, (_, i) => (
              <MenuItem key={i + 1} value={i + 1}>{new Date(0, i).toLocaleString('en-US', { month: 'long' })}</MenuItem>
            ))}
          </TextField>
          <TextField size="small" label="Year" type="number" value={year} onChange={e => setYear(Number(e.target.value))} inputProps={{ min: 1900, max: 9998 }} />
          {calendar && <strong>Expected in: {money.format(calendar.expectedIn)} · Expected out: {money.format(calendar.expectedOut)}{calendar.truncated ? ' · (list truncated — more occurrences beyond the cap)' : ''}</strong>}
        </div>
        {!calendar?.events?.length && <EmptyState message="Nothing due this month." />}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))', gap: 8 }}>
          {Array.from({ length: daysInMonth }, (_, i) => i + 1).map(day => {
            const items = cellFor(day);
            if (!items.length) return null;
            return <div key={day} className="ledger-panel" style={{ padding: 10 }}>
              <strong>{`${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`}</strong>
              {items.map((event, index) => <div key={index}>
                <small>{KIND_LABELS[event.kind] || event.kind}: {event.title}{event.amount != null ? ` · ${money.format(event.amount)}` : ''}</small>
              </div>)}
            </div>;
          })}
        </div>
      </section>
    </>}

    <Dialog open={Boolean(form)} onClose={() => !busy && setForm(null)} fullWidth maxWidth="xs">
      {form && <form onSubmit={save}>
        <DialogTitle>{form.id ? 'Edit planned expense' : 'Plan an expense'}</DialogTitle>
        <DialogContent><Stack spacing={2} sx={{ pt: 1 }}>
          {message && <Alert severity="error">{message}</Alert>}
          <TextField required autoFocus label="Title" name="title" value={form.title} onChange={change} inputProps={{ maxLength: 120 }} />
          <TextField select required label="Category" name="category" value={form.category} onChange={change}>
            {withCustomOptions(expenseCategories, form.category).map(category => <MenuItem key={category} value={category}>{category}</MenuItem>)}
          </TextField>
          <TextField required label="Amount" name="amount" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={form.amount} onChange={change} />
          <TextField required label="Planned date" name="plannedDate" type="date" value={form.plannedDate} onChange={change} InputLabelProps={{ shrink: true }} />
          <AccountSelect value={form.accountId} onChange={change} />
          <TextField label="Notes (optional)" name="notes" value={form.notes || ''} onChange={change} inputProps={{ maxLength: 255 }} multiline rows={2} />
          <p>Confirming later creates one real expense on this date. Planning alone changes no totals.</p>
        </Stack></DialogContent>
        <DialogActions>
          <Button onClick={() => setForm(null)} disabled={busy}>Cancel</Button>
          <Button type="submit" variant="contained" disabled={busy}>{busy ? 'Saving…' : 'Save plan'}</Button>
        </DialogActions>
      </form>}
    </Dialog>

    <ConfirmDialog
      open={Boolean(confirming)}
      onClose={() => setConfirming(null)}
      onConfirm={() => act(confirming.plan, confirming.action)}
      pending={busy}
      title={confirming?.action === 'confirm' ? 'Confirm planned expense?'
        : confirming?.action === 'cancel' ? 'Cancel this plan?'
        : 'Delete this plan?'}
      content={confirming?.action === 'confirm'
        ? `Create a real ${money.format(confirming.plan.amount)} expense on ${confirming.plan.plannedDate}?`
        : confirming?.action === 'cancel'
          ? 'This forecast will be marked cancelled and creates no transaction.'
          : 'This draft plan will be removed permanently.'}
      confirmLabel={confirming?.action === 'confirm' ? 'Confirm expense'
        : confirming?.action === 'cancel' ? 'Cancel plan' : 'Delete'}
      destructive={confirming?.action !== 'confirm'}
    />
  </>;
}
