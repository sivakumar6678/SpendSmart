import { useCallback, useEffect, useState } from 'react';
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, TextField } from '@mui/material';
import { apiService } from '../../services/api';
import { useAppContext } from '../context/dashboardContext';
import AccountSelect from './AccountSelect';
import { localDate, money } from './ledger';

export default function Schedules() {
  const { refreshData } = useAppContext();
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [form, setForm] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const [pending, setPending] = useState(false);
  const load = useCallback(async () => {
    try { setData(await apiService.get('/schedules')); }
    catch (error) { setError(error.message); }
  }, []);
  useEffect(() => { load(); }, [load]);
  const save = async event => {
    event.preventDefault();
    setPending(true);
    setError('');
    try {
      await apiService.post('/schedules', form);
      setForm(null);
      await load();
    } catch (error) { setError(error.message); }
    finally { setPending(false); }
  };
  const apply = async () => {
    setPending(true);
    setError('');
    try {
      const { item, action } = confirm;
      if (action === 'pause' || action === 'resume') {
        const response = await fetch(`${apiService.baseURL}/schedules/${item.id}`, {
          method: 'PATCH', headers: apiService.getHeaders(), body: JSON.stringify({ active: action === 'resume' }),
        });
        await apiService.handleResponse(response);
      } else {
        await apiService.post(`/schedules/${item.id}/occurrences`, { action, dueDate: item.nextDue });
        await refreshData();
      }
      setConfirm(null);
      await load();
    } catch (error) { setError(error.message); }
    finally { setPending(false); }
  };
  const change = event => setForm(old => ({ ...old, [event.target.name]: event.target.value }));
  return <>
    <header className="ledger-heading"><div><h1>Recurring entries</h1><p>Review due bills and income, then record or skip each occurrence.</p></div>
      <Button variant="contained" onClick={() => { setError(''); setForm({ title: '', kind: 'expense', label: '', amount: '', paymentMethod: 'Cash', accountId: '', frequency: 'monthly', nextDue: localDate() }); }}>Add schedule</Button>
    </header>
    {error && !form && !confirm && <Alert severity="error">{error}</Alert>}
    {!data && !error && <p role="status">Loading schedules…</p>}
    {data && <section className="ledger-panel">
      {!data.schedules.length && <p>No schedules yet. Add rent, a subscription, or recurring income.</p>}
      {data.schedules.map(item => <div className="ledger-row" key={item.id}>
        <span className={`ledger-row-icon ${item.kind}`}>{item.kind === 'income' ? '+' : '−'}</span>
        <span><strong>{item.title}</strong><small>{item.frequency} · {item.nextDue} · {item.active ? (item.nextDue <= data.today ? 'Due' : 'Upcoming') : 'Paused'}</small><small>{item.label} · {item.paymentMethod}</small></span>
        <strong>{money.format(item.amount)}</strong>
        <div className="ledger-controls">
          {item.active && item.nextDue <= data.today && <>
            <Button disabled={pending} onClick={() => { setError(''); setConfirm({ item, action: 'record' }); }}>Record</Button>
            <Button disabled={pending} onClick={() => { setError(''); setConfirm({ item, action: 'skip' }); }}>Skip</Button>
          </>}
          <Button disabled={pending} onClick={() => { setError(''); setConfirm({ item, action: item.active ? 'pause' : 'resume' }); }}>{item.active ? 'Pause' : 'Resume'}</Button>
        </div>
      </div>)}
    </section>}
    <Dialog open={Boolean(form)} onClose={() => !pending && setForm(null)} fullWidth maxWidth="sm">
      {form && <form onSubmit={save}><DialogTitle>Add recurring entry</DialogTitle><DialogContent><Stack spacing={2} sx={{ pt: 1 }}>
        {error && <Alert severity="error">{error}</Alert>}
        <TextField required label="Title" name="title" value={form.title} onChange={change} inputProps={{ maxLength: 100 }} />
        <TextField select label="Type" name="kind" value={form.kind} onChange={change}><MenuItem value="expense">Expense</MenuItem><MenuItem value="income">Income</MenuItem></TextField>
        <TextField required label={form.kind === 'income' ? 'Income source' : 'Expense category'} name="label" value={form.label} onChange={change} inputProps={{ maxLength: 100 }} />
        <TextField required type="number" label="Amount" name="amount" value={form.amount} onChange={change} inputProps={{ min: '.01', step: '.01' }} />
        <TextField required label="Payment method" name="paymentMethod" value={form.paymentMethod} onChange={change} inputProps={{ maxLength: 50 }} />
        <AccountSelect value={form.accountId} onChange={change} />
        <TextField select label="Frequency" name="frequency" value={form.frequency} onChange={change}>
          {['weekly', 'monthly', 'yearly'].map(value => <MenuItem key={value} value={value}>{value}</MenuItem>)}
        </TextField>
        <TextField required type="date" label="First due date" name="nextDue" value={form.nextDue} onChange={change} InputLabelProps={{ shrink: true }} />
      </Stack></DialogContent><DialogActions><Button disabled={pending} onClick={() => setForm(null)}>Cancel</Button><Button disabled={pending} type="submit" variant="contained">Save schedule</Button></DialogActions></form>}
    </Dialog>
    <Dialog open={Boolean(confirm)} onClose={() => !pending && setConfirm(null)} fullWidth maxWidth="xs">
      <DialogTitle>{confirm?.action === 'record' ? 'Record transaction' : confirm?.action === 'skip' ? 'Skip occurrence' : 'Change schedule status'}</DialogTitle>
      <DialogContent>
        {error && <Alert severity="error">{error}</Alert>}
        <p>{confirm?.item.title} · {confirm && money.format(confirm.item.amount)}</p>
        <p>{confirm?.action === 'record' ? `Record this entry on its due date, ${confirm.item.nextDue}, and advance to the next occurrence?` :
          confirm?.action === 'skip' ? 'Advance to the next occurrence without recording a transaction?' :
            confirm?.action === 'resume' ? 'Resume from the next unprocessed due date?' : 'Pause this schedule until you resume it?'}</p>
      </DialogContent>
      <DialogActions><Button disabled={pending} onClick={() => setConfirm(null)}>Cancel</Button><Button disabled={pending} variant="contained" onClick={apply}>Confirm</Button></DialogActions>
    </Dialog>
  </>;
}
