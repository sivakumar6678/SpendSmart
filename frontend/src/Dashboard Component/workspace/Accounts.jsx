import { useCallback, useEffect, useState } from 'react';
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, TextField } from '@mui/material';
import { Add, SwapHoriz, WalletOutlined } from '@mui/icons-material';
import { apiService } from '../../services/api';
import { localDate, money } from './ledger';

const kinds = { cash: 'Cash', bank: 'Bank', wallet: 'Wallet', savings: 'Savings' };

export default function Accounts() {
  const [data, setData] = useState(null);
  const [mode, setMode] = useState('');
  const [form, setForm] = useState({});
  const [message, setMessage] = useState('');
  const [pending, setPending] = useState(false);
  const refresh = useCallback(async () => {
    try {
      setData(await apiService.get('/accounts'));
    } catch (error) {
      setMessage(error.message);
    }
  }, []);
  useEffect(() => { refresh(); }, [refresh]);
  const open = (type, kind = 'cash') => {
    setMessage('');
    setForm(type === 'account' ? { name: '', kind, openingBalance: '0' } : { fromAccountId: '', toAccountId: '', amount: '', date: localDate() });
    setMode(type);
  };
  const change = event => setForm(old => ({ ...old, [event.target.name]: event.target.value }));
  const save = async event => {
    event.preventDefault();
    setPending(true);
    setMessage('');
    try {
      if (mode === 'account') {
        if (form.id) await apiService.put(`/accounts/${form.id}`, form);
        else await apiService.post('/accounts', form);
      }
      else if (mode === 'transfer') {
        if (form.id) await apiService.put(`/account-transfers/${form.id}`, form);
        else await apiService.post('/account-transfers', form);
      }
      else await apiService.delete(`/account-transfers/${form.id}`);
      setMode('');
      await refresh();
    } catch (error) {
      setMessage(error.message);
    } finally {
      setPending(false);
    }
  };
  const accountName = id => data.accounts.find(account => account.id === id)?.name;
  return <>
    <header className="ledger-heading"><div><h1>Banks & accounts</h1><p>Add each bank separately, including multiple accounts at the same bank.</p></div>
      <div className="ledger-controls"><Button startIcon={<SwapHoriz />} variant="outlined" disabled={(data?.accounts.length || 0) < 2} onClick={() => open('transfer')}>Transfer</Button>
        <Button startIcon={<Add />} variant="outlined" onClick={() => open('account')}>Add account</Button><Button startIcon={<Add />} variant="contained" onClick={() => open('account', 'bank')}>Add bank</Button></div>
    </header>
    {message && !mode && <Alert severity="error">{message}</Alert>}
    {!data && !message && <p role="status">Loading accounts…</p>}
    {data && <>
      <div className="ledger-metrics">
        <article className="ledger-panel ledger-balance"><WalletOutlined /><h2>Available balance</h2><strong>{money.format(data.availableBalance)}</strong><p>Cash, banks and wallets</p></article>
        <article className="ledger-panel"><h2>Full balance</h2><strong>{money.format(data.fullBalance)}</strong><p>Includes savings</p></article>
        <article className="ledger-panel"><h2>Unassigned activity</h2><strong>{money.format(data.unassignedBalance)}</strong><p>Net transactions without a linked account</p></article>
      </div>
      <div className="ledger-columns">
        <section className="ledger-panel"><h2>Your accounts</h2>
          {!data.accounts.length && <p className="ledger-muted">Add an account to start tracking its balance.</p>}
          {data.accounts.map(account => <div className="ledger-row" key={account.id}>
            <WalletOutlined /><span><strong>{account.name}</strong><small>{kinds[account.kind]}</small></span><strong>{money.format(account.balance)}</strong>
            <Button size="small" onClick={() => { setMessage(''); setForm(account); setMode('account'); }}>Edit</Button>
          </div>)}
        </section>
        <section className="ledger-panel"><h2>Recent transfers</h2>
          {!data.transfers.length && <p className="ledger-muted">No transfers yet.</p>}
          {data.transfers.map(transfer => <div className="ledger-row" key={transfer.id}>
            <SwapHoriz /><span><strong>{accountName(transfer.fromAccountId)} → {accountName(transfer.toAccountId)}</strong><small>{transfer.date}</small></span>
            <strong>{money.format(transfer.amount)}</strong>
            <Button size="small" onClick={() => { setMessage(''); setForm(transfer); setMode('transfer'); }}>Edit</Button>
            <Button size="small" onClick={() => { setMessage(''); setForm(transfer); setMode('delete'); }}>Delete</Button>
          </div>)}
        </section>
      </div>
    </>}
    <Dialog open={Boolean(mode)} onClose={() => !pending && setMode('')} fullWidth maxWidth="xs">
      <form onSubmit={save}>
        <DialogTitle>{mode === 'account' ? (form.id ? 'Edit account' : 'Add an account') : mode === 'transfer' ? (form.id ? 'Edit transfer' : 'Record a transfer') : 'Delete transfer'}</DialogTitle>
        <DialogContent><Stack spacing={2} sx={{ pt: 1 }}>
          {message && <Alert severity="error">{message}</Alert>}
          {mode === 'account' && <>
            <TextField required label={form.kind === 'bank' ? 'Bank account name' : 'Account name'} helperText={form.kind === 'bank' ? 'Use a nickname, such as SBI Salary or HDFC Savings. No account number needed.' : 'Give each account a recognizable name.'} name="name" value={form.name} onChange={change} inputProps={{ maxLength: 80 }} />
            <TextField select label="Account type" name="kind" value={form.kind} onChange={change}>
              {Object.entries(kinds).map(([key, label]) => <MenuItem key={key} value={key}>{label}</MenuItem>)}
            </TextField>
            <TextField required helperText="Correcting this value changes the account balance." label="Opening balance" name="openingBalance" type="number" inputProps={{ step: '0.01' }} value={form.openingBalance} onChange={change} />
          </>}
          {mode === 'transfer' && <>
            {['fromAccountId', 'toAccountId'].map((name, index) => <TextField select required key={name} label={index ? 'To account' : 'From account'} name={name} value={form[name]} onChange={change}>
              {data.accounts.map(account => <MenuItem key={account.id} value={account.id}>{account.name}</MenuItem>)}
            </TextField>)}
            <TextField required label="Amount" name="amount" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={form.amount} onChange={change} />
            <TextField required label="Date" name="date" type="date" value={form.date} onChange={change} InputLabelProps={{ shrink: true }} />
          </>}
          {mode === 'delete' && <p>Deleting this transfer will reverse its effect on both account balances.</p>}
        </Stack></DialogContent>
        <DialogActions><Button onClick={() => setMode('')} disabled={pending}>Cancel</Button><Button type="submit" variant="contained" disabled={pending}>{mode === 'delete' ? 'Delete' : 'Save'}</Button></DialogActions>
      </form>
    </Dialog>
  </>;
}
