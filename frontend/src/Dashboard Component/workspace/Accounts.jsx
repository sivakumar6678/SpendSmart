import { Link, useSearchParams } from 'react-router-dom';
import { useAppContext } from '../context/dashboardContext';
import { AccountTile, Actions, Balances, CreditAccount, LoanAccount } from './AccountViews';
import RecordList from './RecordList';
import { newIdempotencyKey } from '../../offlineQueue';
import { useEffect, useRef, useState } from 'react';
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, TextField } from '@mui/material';
import { Add, SwapHoriz, AccountBalanceOutlined, SavingsOutlined, TuneOutlined, CreditCardOutlined, PaidOutlined } from '@mui/icons-material';
import { apiService } from '../../services/api';
import { localDate, money } from './ledger';
import { useSavingsVisibility } from './useSavingsVisibility';
import LoadingIndicator from '../components/common/LoadingIndicator';
import EmptyState from '../components/common/EmptyState';

const kinds = { cash: 'Cash', bank: 'Bank', wallet: 'Wallet', savings: 'Savings' };

const sections = [
  { id: 'accounts', label: 'Accounts', title: 'Your accounts', icon: AccountBalanceOutlined },
  { id: 'pockets', label: 'Pockets', title: 'Savings pockets', icon: SavingsOutlined },
  { id: 'cards', label: 'Cards & Pay Later', title: 'Credit cards & Pay Later', icon: CreditCardOutlined },
  { id: 'loans', label: 'Loans', title: 'Loans', icon: PaidOutlined },
  { id: 'transfers', label: 'Transfers', title: 'Transfers', icon: SwapHoriz },
  { id: 'adjustments', label: 'Adjustments', title: 'Balance adjustments', icon: TuneOutlined },
];

export default function Accounts() {
  const { revision, wallet: data, loading, refreshData } = useAppContext();
  const [transfers, setTransfers] = useState([]);
  const [mode, selectMode] = useState('');
  const receipt = useRef();
  const setMode = value => {
    receipt.current = value ? newIdempotencyKey() : null;
    if (!value) setMessage('');
    else setNotice('');
    selectMode(value);
  };
  const [form, setForm] = useState({});
  const [notice, setNotice] = useState('');
  const [message, setMessage] = useState('');
  const [pending, setPending] = useState(false);
  const { showSavings, setShowSavings, savingsPinDialog } = useSavingsVisibility();
  const [cards, setCards] = useState([]);
  const [loans, setLoans] = useState([]);
  // Phase 2.3 remainder: signed balance-only adjustments.
  const [adjustments, setAdjustments] = useState([]);
  const [loadState, setLoadState] = useState({});
  useEffect(() => {
    let active = true;
    const load = (key, promise, field, update) => {
      promise.then(result => {
        if (!active) return;
        update(result[field]);
        setLoadState(old => ({ ...old, [key]: { revision } }));
      }).catch(error => {
        if (active) setLoadState(old => ({ ...old, [key]: { revision, error: error.message } }));
      });
    };
    load('cards', apiService.get('/credit-cards'), 'cards', setCards);
    load('loans', apiService.get('/loans'), 'loans', setLoans);
    load('adjustments', apiService.collection('/adjustments/filter', 'adjustments'), 'adjustments', setAdjustments);
    load('transfers', apiService.collection('/account-transfers', 'transfers'), 'transfers', setTransfers);
    return () => { active = false; };
  }, [revision]);
  const open = (type, kind = 'cash') => {
    setMessage('');
    setForm(type === 'account' ? { name: '', kind, openingBalance: '0' }
      : type === 'pocket' ? { name: '', accountId: data?.accounts?.[0]?.id ?? '', reservedAmount: '0' }
      : type === 'card' ? { name: '', creditLimit: '', statementDay: 1, dueDay: 15 }
      : type === 'loan' ? { name: '', direction: 'borrowed', principalAmount: '', annualRate: '0', accountId: data?.accounts?.[0]?.id ?? '', startDate: localDate(), expectedEmi: '', nextDue: '' }
      : type === 'adjustment' ? { accountId: data?.accounts?.[0]?.id ?? '', amount: '', date: localDate(), notes: '' }
      : { fromAccountId: '', toAccountId: '', amount: '', date: localDate() });
    setMode(type);
  };
  const change = event => setForm(old => ({ ...old, [event.target.name]: event.target.value }));
  const save = async event => {
    event.preventDefault();
    if (pending) return;
    setPending(true);
    const payment = { ...form, idempotencyKey: receipt.current };
    if (!payment.principalAmount && !payment.interestAmount) {
      delete payment.principalAmount;
      delete payment.interestAmount;
    }
    setMessage('');
    try {
      if (mode === 'account') {
        if (form.id) await apiService.put(`/accounts/${form.id}`, form);
        else {
          await apiService.post('/accounts', form);
          setParams({ view: 'accounts' });
        }
      }
      else if (mode === 'account-delete') {
        await apiService.delete(`/accounts/${form.id}`);
      }
      else if (mode === 'pocket') {
        if (form.id) await apiService.put(`/savings-pockets/${form.id}`, form);
        else await apiService.post('/savings-pockets', form);
      }
      else if (mode === 'pocket-delete') {
        await apiService.delete(`/savings-pockets/${form.id}`);
      }
      else if (mode === 'card') {
        const card = { ...form, statementDay: Number(form.statementDay), dueDay: Number(form.dueDay) };
        if (form.id) await apiService.put(`/credit-cards/${form.id}`, card);
        else await apiService.post('/credit-cards', card);
      }
      else if (mode === 'card-delete') {
        await apiService.delete(`/credit-cards/${form.id}`);
      }
      else if (mode === 'charge') {
        await apiService.post(`/credit-cards/${form.cardId}/charges`, payment);
      }
      else if (mode === 'emi') {
        await apiService.post(`/credit-cards/${form.cardId}/charges/${form.transactionId}/emi`, { ...form, tenureMonths: Number(form.tenureMonths) });
      }
      else if (mode === 'plan-bill') {
        await apiService.planned.add({
          title: form.title,
          category: 'Bills',
          amount: form.amount,
          plannedDate: form.plannedDate,
          accountId: form.accountId,
          cardId: form.cardId,
        });
        setNotice(form.title + ' planned for ' + form.plannedDate + '.');
      }
      else if (mode === 'pay' && form.planId) {
        await apiService.post(`/credit-cards/${form.cardId}/emi-plans/${form.planId}/payments`, payment);
      }
      else if (mode === 'pay') {
        await apiService.post(`/credit-cards/${form.cardId}/payments`, payment);
      }
      else if (mode === 'fee') {
        await apiService.post(`/credit-cards/${form.cardId}/fees`, payment);
      }
      else if (mode === 'loan') {
        if (form.id) await apiService.put(`/loans/${form.id}`, form);
        else await apiService.post('/loans', form);
      }
      else if (mode === 'loan-delete') {
        await apiService.delete(`/loans/${form.id}`);
      }
      else if (mode === 'loan-fee') {
        await apiService.post(`/loans/${form.loanId}/fees`, payment);
      }
      else if (mode === 'repay') {
        await apiService.post(`/loans/${form.loanId}/repayments`, payment);
      }
      else if (mode === 'adjustment') {
        if (form.id) await apiService.put(`/adjustments/${form.id}`, form);
        else await apiService.post('/adjustments', form);
      }
      else if (mode === 'adjustment-delete') {
        await apiService.delete(`/adjustments/${form.id}`);
      }
      else if (mode === 'transfer') {
        if (form.id) await apiService.put(`/account-transfers/${form.id}`, form);
        else await apiService.post('/account-transfers', form);
      }
      else if (mode === 'delete') await apiService.delete(`/account-transfers/${form.id}`);
      setMode('');
    } catch (error) {
      setMessage(error.message);
    } finally {
      setPending(false);
    }
  };
  const start = (type, values) => {
    setMessage('');
    setForm(values);
    setMode(type);
  };
  const accountName = id => data.accounts.find(a => a.id === id)?.name;
  const privateAccount = id => !showSavings && data.accounts.some(a => a.id === id && a.kind === 'savings');
  const privateTransfer = t => privateAccount(t.fromAccountId) || privateAccount(t.toAccountId);
  const visibleAccounts = data?.accounts.filter(account => !privateAccount(account.id)) || [];
  const canTransfer = data?.accounts.length >= 2;
  const [params, setParams] = useSearchParams();
  const view = sections.find(section => section.id === params.get('view')) || sections[0];
  const active = view.id;
  const state = loadState[active];
  const waiting = !['accounts', 'pockets'].includes(active) && !state;
  const debtActions = { start, accountName, accountId: data?.accounts[0]?.id ?? '' };
  const hidden = <span aria-label="Savings hidden">••••••</span>;
  const deleting = mode === 'delete' || mode.endsWith('-delete');
  return <div className="accounts-page">
    <header className="ledger-heading">
      <div><span className="accounts-kicker">Money management</span><h1>Banks &amp; accounts</h1></div>
      <div className="accounts-buttons">
        <Button startIcon={<SwapHoriz />} variant="outlined" disabled={!canTransfer} onClick={() => open('transfer')}>Transfer</Button>
        <Button startIcon={<Add />} variant="contained" onClick={() => open('account')}>Add account</Button>
      </div>
    </header>
    {notice && <Alert severity="success" onClose={() => setNotice('')}>
      {notice} <Button component={Link} to="/dashboard/planned" size="small">View plans</Button>
    </Alert>}
    {message && !mode && <Alert severity="error">{message}</Alert>}
    {!data && (loading ? <LoadingIndicator label="Loading accounts…" /> :
      <Alert severity="error" action={<Button onClick={refreshData}>Retry</Button>}>Accounts could not be loaded.</Alert>)}
    {data && <>
      {savingsPinDialog}
      <Balances data={data} showSavings={showSavings} toggle={() => setShowSavings(!showSavings)} />
      <nav className="accounts-nav" aria-label="Account sections">
        {sections.map(({ id, label, icon: Icon }) => <Link key={id} to={'?view=' + id}
          aria-current={id === active ? 'page' : undefined} onClick={() => setMessage('')}>
          <Icon fontSize="small" />{label}
        </Link>)}
      </nav>
      <section className="accounts-panel" aria-labelledby="accounts-title">
        <header className="accounts-panel-heading">
          <h2 id="accounts-title">{view.title}</h2>
          <div className="accounts-buttons">
            {active === 'accounts' && <Button startIcon={<AccountBalanceOutlined />} onClick={() => open('account', 'bank')}>Add bank</Button>}
            {active === 'pockets' && <Button startIcon={<Add />} disabled={!data.accounts.length} onClick={() => open('pocket')}>Add pocket</Button>}
            {active === 'cards' && <>
              <Button startIcon={<Add />} onClick={() => start('card', { name: '', creditLimit: '', statementDay: 1, dueDay: 15, payLater: true })}>Add Pay Later</Button>
              <Button variant="contained" startIcon={<Add />} onClick={() => open('card')}>Add credit card</Button>
            </>}
            {active === 'loans' && <Button startIcon={<Add />} onClick={() => open('loan')}>Add loan</Button>}
            {active === 'adjustments' && <Button startIcon={<Add />} disabled={!data.accounts.length} onClick={() => open('adjustment')}>Add adjustment</Button>}
          </div>
        </header>
        {waiting ? <LoadingIndicator label={'Loading ' + view.label + '…'} /> : state?.error ?
          <Alert severity="error" action={<Button onClick={refreshData}>Retry</Button>}>{state.error}</Alert> :
          <div key={active + showSavings} aria-busy={Boolean(state && state.revision !== revision)}>
        {active === 'accounts' && <>
          {!data.accounts.length && <EmptyState message="Add your first bank, cash, wallet or savings account to get started." />}
          {!visibleAccounts.length && data.accounts.length > 0 && <EmptyState message="Show savings balances to see your accounts." />}
          <RecordList compact rows={visibleAccounts} label="accounts" text={a => [a.name, kinds[a.kind]]} group={a => kinds[a.kind]}
            filterLabel="Account type" amount={a => showSavings ? a.balance : a.availableAccountBalance}>
            {page => <div className="account-grid">{page.map(account => <AccountTile key={account.id} account={account}
              kind={kinds[account.kind]} showSavings={showSavings} canTransfer={canTransfer} start={start} />)}</div>}
          </RecordList>
        </>}
        {active === 'pockets' && <>
          <p className="account-hint">Reserved money stays in its account and reduces the amount available to spend.</p>
          {!data.pockets.length && <EmptyState message={data.accounts.length ? 'Create a pocket for a bill or savings goal.' : 'Add an account before creating a pocket.'} />}
          <RecordList compact rows={data.pockets} label="pockets" text={p => [p.name, accountName(p.accountId)]}
            group={p => accountName(p.accountId)} filterLabel="Account" amount={showSavings ? p => p.reservedAmount : undefined}>
            {page => page.map(pocket => <div className="account-line" key={pocket.id}>
              <span className="account-symbol"><SavingsOutlined /></span>
              <span>{pocket.name}<small>{accountName(pocket.accountId)}</small></span>
              <strong>{showSavings ? money.format(pocket.reservedAmount) : hidden}</strong>
              {showSavings && <Actions name={pocket.name} edit={() => start('pocket', pocket)} remove={() => start('pocket-delete', pocket)} />}
            </div>)}
          </RecordList>
          {!showSavings && data.pockets.length > 0 && <Button onClick={() => setShowSavings(true)}>Show savings to manage pockets</Button>}
        </>}
        {active === 'cards' && <>
          {!cards.length && <EmptyState message="Add a credit card or Pay Later account to track purchases, statements and payments." />}
          <RecordList compact rows={cards} label="cards" text={c => [c.name, c.payLater ? 'Pay Later' : 'Credit card', c.status]}
            group={c => c.status} filterLabel="Bill status" date={c => c.dueDate} amount={c => c.outstanding}>
            {page => page.map(card => <CreditAccount key={card.id} card={card} revision={revision} {...debtActions} />)}
          </RecordList>
        </>}
        {active === 'loans' && <>
          {!loans.length && <EmptyState message="Add a loan to track principal, interest and repayments for money you borrow or lend." />}
          <RecordList compact rows={loans} label="loans" text={l => [l.name, l.direction]} group={l => l.direction}
            filterLabel="Direction" date={l => l.nextDue} amount={l => l.outstandingPrincipal}>
            {page => page.map(loan => <LoanAccount key={loan.id} loan={loan} {...debtActions} />)}
          </RecordList>
        </>}
        {active === 'adjustments' && <>
          <p className="account-hint">Corrections change the account balance only. Income and expenses stay the same.</p>
          {!adjustments.length && <EmptyState message="No balance corrections recorded." />}
          <RecordList compact rows={adjustments} label="adjustments" text={a => privateAccount(a.accountId) ? ['Hidden'] : [accountName(a.accountId), a.notes]}
            date={a => a.date} amount={a => privateAccount(a.accountId) ? null : a.amount}>
            {page => page.map(adj => <div className="account-line" key={adj.id}>
              <span className="account-symbol"><TuneOutlined /></span>
              <span>{privateAccount(adj.accountId) ? hidden : accountName(adj.accountId)}
                <small>{adj.date}{!privateAccount(adj.accountId) && adj.notes ? ' · ' + adj.notes : ''}</small></span>
              <strong>{privateAccount(adj.accountId) ? hidden : money.format(adj.amount)}</strong>
              {!privateAccount(adj.accountId) && <Actions name={'adjustment on ' + adj.date} edit={() => start('adjustment', adj)} remove={() => start('adjustment-delete', adj)} />}
            </div>)}
          </RecordList>
        </>}
        {active === 'transfers' && <>
          {!transfers.length && <EmptyState message={canTransfer ? 'Use Transfer to move money between accounts.' : 'You need two accounts to make a transfer.'} />}
          <RecordList compact rows={transfers} label="transfers" text={t => privateTransfer(t) ? ['Hidden'] : [accountName(t.fromAccountId), accountName(t.toAccountId)]}
            date={t => t.date} amount={t => privateTransfer(t) ? null : t.amount}>
            {page => page.map(t => <div className="account-line" key={t.id}>
              <span className="account-symbol"><SwapHoriz /></span>
              <span>{privateTransfer(t) ? hidden : accountName(t.fromAccountId) + ' → ' + accountName(t.toAccountId)}<small>{t.date}</small></span>
              <strong>{privateTransfer(t) ? hidden : money.format(t.amount)}</strong>
              {!privateTransfer(t) && <Actions name={'transfer on ' + t.date} edit={() => start('transfer', t)} remove={() => start('delete', t)} />}
            </div>)}
          </RecordList>
        </>}
          </div>}
      </section>
    </>}
    <Dialog className="account-dialog" open={Boolean(mode)} onClose={() => !pending && setMode('')} fullWidth maxWidth="xs">
      <form onSubmit={save}>
        <DialogTitle>{{ card: form.id ? 'Edit credit card or pay later' : form.payLater ? 'Add pay later' : 'Add credit card', 'account-delete': 'Delete account', 'card-delete': 'Delete credit card', charge: 'Record card purchase', emi: 'Plan installments', pay: 'Pay credit card', 'plan-bill': 'Plan card bill', loan: form.id ? 'Edit loan' : 'Add loan', 'loan-delete': 'Delete loan', repay: 'Record repayment', 'loan-fee': 'Record paid loan fee' }[mode] || (mode === 'account' ? (form.id ? 'Edit account' : form.kind === 'bank' ? 'Add bank account' : 'Add an account') : mode === 'pocket' ? (form.id ? 'Edit pocket' : 'Add pocket') : mode === 'pocket-delete' ? 'Delete pocket' : mode === 'transfer' ? (form.id ? 'Edit transfer' : 'Record a transfer') : mode === 'adjustment' ? (form.id ? 'Edit adjustment' : 'Add adjustment') : mode === 'adjustment-delete' ? 'Delete adjustment' : mode === 'fee' ? 'Post interest / fee' : 'Delete transfer')}</DialogTitle>
        <DialogContent><Stack spacing={2} sx={{ pt: 1 }}>
          {form.cardId && <strong>{cards.find(card => card.id === form.cardId)?.name}</strong>}
          {form.loanId && <strong>{loans.find(loan => loan.id === form.loanId)?.name}</strong>}
          {message && <Alert severity="error">{message}</Alert>}
          {mode === 'account' && <>
            <TextField required label={form.kind === 'bank' ? 'Bank account name' : 'Account name'} helperText={form.kind === 'bank' ? 'Use a nickname, such as SBI Salary or HDFC Savings. No account number needed.' : 'Give each account a recognizable name.'} name="name" value={form.name} onChange={change} inputProps={{ maxLength: 80 }} />
            <TextField select label="Account type" name="kind" value={form.kind} onChange={change}>
              {Object.entries(kinds).map(([key, label]) => <MenuItem key={key} value={key}>{label}</MenuItem>)}
            </TextField>
            <TextField required helperText="Correcting this value changes the account balance." label="Opening balance" name="openingBalance" type="number" inputProps={{ step: '0.01' }} value={form.openingBalance} onChange={change} />
          </>}
          {mode === 'account-delete' && <p>Delete {form.name}? Accounts with a nonzero opening balance or linked records cannot be deleted.</p>}
          {mode === 'transfer' && <>
            <Button type="button" startIcon={<SwapHoriz />} disabled={!form.fromAccountId || !form.toAccountId}
              onClick={() => setForm(old => ({ ...old, fromAccountId: old.toAccountId, toAccountId: old.fromAccountId }))}>Swap accounts</Button>
            {['fromAccountId', 'toAccountId'].map((name, index) => <TextField select required key={name} label={index ? 'To account' : 'From account'} name={name} value={form[name]} onChange={change}>
              {data.accounts.map(account => <MenuItem key={account.id} value={account.id} disabled={account.id === (index ? form.fromAccountId : form.toAccountId)}>{account.name}</MenuItem>)}
            </TextField>)}
            <TextField required label="Amount" name="amount" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={form.amount} onChange={change} />
            <TextField required label="Date" name="date" type="date" value={form.date} onChange={change} InputLabelProps={{ shrink: true }} />
          </>}
          {mode === 'pocket' && <>
            <TextField required label="Pocket name" name="name" value={form.name} onChange={change} inputProps={{ maxLength: 80 }} helperText="For example: Emergency fund, Trip to Goa." />
            <TextField select required label="Account" name="accountId" value={form.accountId} onChange={change}>
              {data.accounts.map(account => <MenuItem key={account.id} value={account.id}>{account.name}</MenuItem>)}
            </TextField>
            <TextField required helperText="Cannot exceed the account balance minus other reservations." label="Reserved amount" name="reservedAmount" type="number" inputProps={{ min: '0', step: '0.01' }} value={form.reservedAmount} onChange={change} />
          </>}
          {mode === 'pocket-delete' && <p>Deleting this pocket releases its reservation. The account balance itself does not change.</p>}
          {mode === 'card' && <>
            <TextField select label="Type" name="payLater" value={form.payLater ?? false} onChange={change}>
              <MenuItem value={false}>Credit card</MenuItem><MenuItem value={true}>Pay Later</MenuItem>
            </TextField>
            <TextField required type="number" label="Minimum due (%)" name="minDuePercent" value={form.minDuePercent ?? '5'} onChange={change} inputProps={{ min: 0, max: 100, step: '0.001' }} />
            <TextField required label="Card name"  name="name" value={form.name} onChange={change} inputProps={{ maxLength: 80 }} helperText="A nickname such as HDFC Regalia. No card number is stored." />
            <TextField required label="Credit limit" name="creditLimit" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={form.creditLimit} onChange={change} />
            <TextField required label="Bill generated day (1–31)" helperText="Short months use the last day. The due date follows the bill." name="statementDay" type="number" inputProps={{ min: 1, max: 31, step: 1 }} value={form.statementDay} onChange={change} />
            <TextField required label="Bill due day (1–31)" helperText="Day of each month when payment is due." name="dueDay" type="number" inputProps={{ min: 1, max: 31, step: 1 }} value={form.dueDay} onChange={change} />
          </>}
          {mode === 'charge' && <>
            <TextField required label="Category" name="category" value={form.category} onChange={change} />
            <TextField required label="Amount" name="amount" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={form.amount} onChange={change} />
            <TextField required label="Date" name="date" type="date" value={form.date} onChange={change} InputLabelProps={{ shrink: true }} />
            <p>Counts as an expense and increases the card balance owed.</p>
          </>}
          {mode === 'emi' && <>
            <TextField required label="Months" name="tenureMonths" type="number" inputProps={{ min: 1, max: 60 }} value={form.tenureMonths} onChange={change} />
            <TextField required label="Annual rate (%)" name="annualRate" type="number" inputProps={{ min: 0, max: 100, step: '0.001' }} value={form.annualRate} onChange={change} />
            <TextField required label="First installment" name="startDate" type="date" value={form.startDate} onChange={change} />
            <p>Installments are estimates. Enter actual interest separately when billed. Use Pay EMI to allocate a payment to this plan.</p>
          </>}
          {mode === 'plan-bill' && <>
            <TextField required label="Bill title" name="title" value={form.title} onChange={change} inputProps={{ maxLength: 120 }} />
            <TextField required label="Planned bill amount" name="amount" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={form.amount} onChange={change} />
            <TextField required label="Payment date" name="plannedDate" type="date" value={form.plannedDate} onChange={change} InputLabelProps={{ shrink: true }} />
            <TextField select required label="Pay from account" name="accountId" value={form.accountId} onChange={change}>
              {data.accounts.map(account => <MenuItem key={account.id} value={account.id}>{account.name}</MenuItem>)}
            </TextField>
            <p>This creates a planning record only. Paying it later settles the card and does not create an expense.</p>
          </>}
          {mode === 'pay' && <>
            <TextField select required label="Pay from account" name="accountId" value={form.accountId} onChange={change}>
              {data.accounts.map(account => <MenuItem key={account.id} value={account.id}>{account.name}</MenuItem>)}
            </TextField>
            <TextField required label="Amount" name="amount" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={form.amount} onChange={change} />
            <TextField required label="Date" name="date" type="date" value={form.date} onChange={change} InputLabelProps={{ shrink: true }} />
            <p>Settling the card is not a new expense; the funding account balance decreases.</p>
          </>}
          {mode === 'card-delete' && <p>Delete {form.name}? Cards with charges or payments cannot be deleted.</p>}
          {mode === 'fee' && <>
            <TextField select required label="Type" name="kind" value={form.kind} onChange={change}>
              <MenuItem value="interest">Interest</MenuItem>
              <MenuItem value="fee">Fee</MenuItem>
            </TextField>
            <TextField required label="Amount" name="amount" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={form.amount} onChange={change} />
            <TextField required label="Date" name="date" type="date" value={form.date} onChange={change} InputLabelProps={{ shrink: true }} />
            <TextField label="Notes (optional)" name="notes" value={form.notes} onChange={change} />
            <p>Counts as an expense and increases the card balance owed.</p>
          </>}
          {mode === 'loan' && <>
            <TextField required label="Loan name" name="name" value={form.name} onChange={change} inputProps={{ maxLength: 80 }} helperText="For example: Home loan, lent to Asha." />
            <TextField select required label="Direction" name="direction" value={form.direction} onChange={change}>
              <MenuItem value="borrowed">I borrowed</MenuItem>
              <MenuItem value="lent">I lent</MenuItem>
            </TextField>
            <TextField required label="Principal amount" name="principalAmount" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={form.principalAmount} onChange={change} />
            <TextField label="Annual interest rate (%)" name="annualRate" type="number" inputProps={{ min: '0', max: '100', step: '0.001' }} value={form.annualRate} onChange={change} helperText="Used only to split repayments when you don’t enter a split." />
            <TextField select label="Linked account (optional)" name="accountId" value={form.accountId} onChange={change}>
              <MenuItem value="">None</MenuItem>
              {data.accounts.map(account => <MenuItem key={account.id} value={account.id}>{account.name}</MenuItem>)}
            </TextField>
            <TextField required label="Start date" name="startDate" type="date" value={form.startDate} onChange={change} InputLabelProps={{ shrink: true }} />
            <TextField label="Expected EMI (optional)" name="expectedEmi" type="number" inputProps={{ min: '0', step: '0.01' }} value={form.expectedEmi} onChange={change} />
            <TextField label="Next due date (optional)" name="nextDue" type="date" value={form.nextDue} onChange={change} InputLabelProps={{ shrink: true }} />
          </>}
          {(mode === 'repay' || mode === 'loan-fee') && <>
            {mode === 'repay' && <>
              <p>Leave both blank for an estimated split, or enter both portions including any zero.</p>
              {['principalAmount', 'interestAmount'].map(field => <TextField key={field} type="number" label={field === 'principalAmount' ? 'Principal' : 'Interest'} name={field} value={form[field] ?? ''} onChange={change} required={Boolean(form.principalAmount || form.interestAmount)} inputProps={{ min: '0', step: '0.01' }} />)}
            </>}
            <TextField select required label="Through account" name="accountId" value={form.accountId} onChange={change}>
              {data.accounts.map(account => <MenuItem key={account.id} value={account.id}>{account.name}</MenuItem>)}
            </TextField>
            <TextField required label="Amount" name="amount" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={form.amount} onChange={change} />
            <TextField required label="Date" name="date" type="date" value={form.date} onChange={change} InputLabelProps={{ shrink: true }} />
          </>}
          {mode === 'adjustment' && <>
            <TextField select required label="Account" name="accountId" value={form.accountId} onChange={change}>
              {data.accounts.map(account => <MenuItem key={account.id} value={account.id}>{account.name}</MenuItem>)}
            </TextField>
            <TextField required label="Amount (+ adds, − removes)" name="amount" type="number" inputProps={{ step: '0.01' }} value={form.amount} onChange={change} helperText="Signed correction. Never counts as income or expense." />
            <TextField required label="Date" name="date" type="date" value={form.date} onChange={change} InputLabelProps={{ shrink: true }} />
            <TextField required label="Reason" name="notes" value={form.notes} onChange={change} inputProps={{ maxLength: 255 }} multiline rows={2} />
          </>}
          {mode === 'adjustment-delete' && <p>Deleting this adjustment reverses its effect on the account balance.</p>}
          {mode === 'loan-delete' && <p>Delete {form.name}? Only loans with no repayments or fees can be deleted.</p>}
          {mode === 'delete' && <p>Deleting this transfer will reverse its effect on both account balances.</p>}
        </Stack></DialogContent>
        <DialogActions><Button onClick={() => setMode('')} disabled={pending}>Cancel</Button><Button type="submit" color={deleting ? 'error' : 'primary'} variant="contained" disabled={pending}>{pending ? 'Saving…' : deleting ? 'Delete' : 'Save'}</Button></DialogActions>
      </form>
    </Dialog>
  </div>;
}
