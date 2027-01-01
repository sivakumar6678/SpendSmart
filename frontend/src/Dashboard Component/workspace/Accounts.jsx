import { Link } from 'react-router-dom';
import { useAppContext } from '../context/dashboardContext';
import RecordList from './RecordList';
import { useEffect, useState } from 'react';
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, TextField } from '@mui/material';
import { Add, SwapHoriz, VisibilityOffOutlined, VisibilityOutlined, WalletOutlined } from '@mui/icons-material';
import { apiService } from '../../services/api';
import { localDate, money } from './ledger';
import { toMinorUnits } from './money';
import LoadingIndicator from '../components/common/LoadingIndicator';
import EmptyState from '../components/common/EmptyState';

const kinds = { cash: 'Cash', bank: 'Bank', wallet: 'Wallet', savings: 'Savings' };

export default function Accounts() {
  const { revision, wallet: data } = useAppContext();
  const [transfers, setTransfers] = useState([]);
  const [mode, setMode] = useState('');
  const [form, setForm] = useState({});
  const [message, setMessage] = useState('');
  const [pending, setPending] = useState(false);
  // Checkpoint 2.1: reserved savings hidden by default on every app
  // opening (this mount); reveal is explicit and session-only — never
  // persisted, so leaving/reloading the page hides savings again.
  const [showSavings, setShowSavings] = useState(false);
  const [cards, setCards] = useState([]);
  const [loans, setLoans] = useState([]);
  // Phase 2.3 remainder: signed balance-only adjustments.
  const [adjustments, setAdjustments] = useState([]);
  // Phase 2.5 completion: derived statement snapshot per card.
  const [statement, setStatement] = useState(null);
  useEffect(() => {
    let active = true;
    setStatement(null);
    Promise.all([
      apiService.get('/credit-cards'), apiService.get('/loans'),
      apiService.collection('/adjustments/filter', 'adjustments'),
      apiService.collection('/account-transfers', 'transfers'),
    ]).then(([credit, debt, changes, moves]) => {
      if (!active) return;
      setCards(credit.cards);
      setLoans(debt.loans);
      setAdjustments(changes.adjustments);
      setTransfers(moves.transfers);
    }).catch(error => { if (active) setMessage(error.message); });
    return () => { active = false; };
  }, [revision]);
  const open = (type, kind = 'cash') => {
    setMessage('');
    setForm(type === 'account' ? { name: '', kind, openingBalance: '0' }
      : type === 'pocket' ? { name: '', accountId: data?.accounts?.[0]?.id ?? '', reservedAmount: '0' }
      : type === 'card' ? { name: '', creditLimit: '', statementDay: 1, dueDay: 15 }
      : type === 'charge' ? { cardId: cards?.[0]?.id ?? '', category: 'Food', amount: '', date: localDate() }
      : type === 'pay' ? { cardId: cards?.[0]?.id ?? '', accountId: data?.accounts?.[0]?.id ?? '', amount: '', date: localDate() }
      : type === 'fee' ? { cardId: cards?.[0]?.id ?? '', kind: 'fee', amount: '', date: localDate(), notes: '' }
      : type === 'loan' ? { name: '', direction: 'borrowed', principalAmount: '', annualRate: '0', accountId: data?.accounts?.[0]?.id ?? '', startDate: localDate(), expectedEmi: '', nextDue: '' }
      : type === 'repay' ? { loanId: loans?.[0]?.id ?? '', accountId: data?.accounts?.[0]?.id ?? '', amount: '', date: localDate() }
      : type === 'adjustment' ? { accountId: data?.accounts?.[0]?.id ?? '', amount: '', date: localDate(), notes: '' }
      : { fromAccountId: '', toAccountId: '', amount: '', date: localDate() });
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
        await apiService.post(`/credit-cards/${form.cardId}/charges`, form);
      }
      else if (mode === 'pay') {
        await apiService.post(`/credit-cards/${form.cardId}/payments`, form);
      }
      else if (mode === 'fee') {
        await apiService.post(`/credit-cards/${form.cardId}/fees`, form);
      }
      else if (mode === 'loan') {
        if (form.id) await apiService.put(`/loans/${form.id}`, form);
        else await apiService.post('/loans', form);
      }
      else if (mode === 'loan-delete') {
        await apiService.delete(`/loans/${form.id}`);
      }
      else if (mode === 'repay') {
        await apiService.post(`/loans/${form.loanId}/repayments`, form);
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
      else await apiService.delete(`/account-transfers/${form.id}`);
      setMode('');
    } catch (error) {
      setMessage(error.message);
    } finally {
      setPending(false);
    }
  };
  const accountName = id => data.accounts.find(account => account.id === id)?.name;
  const hasSavings = Boolean(data?.accounts?.some(a => a.kind === 'savings') || data?.pockets?.length);
  const savingsHidden = account => account.kind === 'savings' && !showSavings;
  const visibleAccounts = data ? data.accounts.filter(account => showSavings || !savingsHidden(account)) : [];
  const isSavingsTransfer = transfer => {
    const from = data?.accounts.find(account => account.id === transfer.fromAccountId);
    const to = data?.accounts.find(account => account.id === transfer.toAccountId);
    return from?.kind === 'savings' || to?.kind === 'savings';
  };
  return <>
    <header className="ledger-heading"><div><h1>Banks & accounts</h1><p>Add each bank separately, including multiple accounts at the same bank.</p></div>
      <div className="ledger-controls"><Button startIcon={<SwapHoriz />} variant="outlined" disabled={(data?.accounts.length || 0) < 2} onClick={() => open('transfer')}>Transfer</Button>
        <Button startIcon={<Add />} variant="outlined" onClick={() => open('account')}>Add account</Button><Button startIcon={<Add />} variant="contained" onClick={() => open('account', 'bank')}>Add bank</Button></div>
    </header>
    {message && !mode && <Alert severity="error">{message}</Alert>}
    {!data && !message && <LoadingIndicator label="Loading accounts…" />}
    {data && <>
      <div className="ledger-metrics">
        <article className="ledger-panel ledger-balance"><WalletOutlined /><h2>Available balance</h2><strong>{money.format(data.availableBalance)}</strong><p>Excludes savings accounts and pocket reservations</p></article>
        <article className="ledger-panel"><h2>Reserved in pockets</h2><strong>{showSavings ? money.format(data.reservedBalance) : '••••••'}</strong><p>Virtual reservations; money stays in its account</p></article>
        <article className="ledger-panel"><h2>Full balance</h2>
          {showSavings
            ? <><strong>{money.format(data.fullBalance)}</strong><p>Includes savings</p></>
            : <><strong aria-label="Savings hidden">••••••</strong>
              <p>Savings hidden. Use “Show savings balances” to reveal them for this visit.</p></>}
        </article>
        <article className="ledger-panel"><h2>Unassigned activity</h2><strong>{money.format(data.unassignedBalance)}</strong><p>Net transactions without a linked account</p></article>
      </div>
      <div className="ledger-columns">
        <section className="ledger-panel"><h2>Your accounts</h2>
          {!data.accounts.length && <EmptyState message="Add an account to start tracking its balance." />}
          <RecordList rows={visibleAccounts} label='accounts' text={a => [a.name, kinds[a.kind]]} group={a => kinds[a.kind]} amount={a => showSavings ? a.balance : a.availableAccountBalance}>{page => page.map(account => <div className="ledger-row" key={account.id}>
            <WalletOutlined /><span><strong>{account.name}</strong><small>{kinds[account.kind]}{showSavings && toMinorUnits(account.reservedBalance) > 0n ? ` · ${money.format(account.reservedBalance)} reserved` : ''}</small></span><strong>{money.format(showSavings ? account.balance : account.availableAccountBalance)}</strong>
            <Button size="small" component={Link} to={'/dashboard/history?accountId=' + account.id}>Activity</Button>
            <Button size="small" onClick={() => { setMessage(''); setForm({ accountId: account.id, amount: '', date: localDate(), notes: '' }); setMode('adjustment'); }}>Adjust</Button>
            <Button size="small" onClick={() => { setMessage(''); setForm(account); setMode('account'); }}>Edit</Button>
            <Button size="small" onClick={() => { setMessage(''); setForm(account); setMode('account-delete'); }}>Delete</Button>
          </div>)}</RecordList>
          {hasSavings && !showSavings && <EmptyState
            message="Savings accounts are hidden on this visit."
            action={<Button size="small" startIcon={<VisibilityOutlined />} onClick={() => setShowSavings(true)}>Show savings balances</Button>} />}
          {showSavings && <EmptyState
            message="Savings balances are visible for this visit only and will hide again when you leave this page."
            action={<Button size="small" startIcon={<VisibilityOffOutlined />} onClick={() => setShowSavings(false)}>Hide savings</Button>} />}
        </section>
        <section className="ledger-panel"><h2>Savings pockets</h2>
          <p>Reserve part of an account for a purpose without moving money. Reserved amounts reduce available balance only.</p>
          {!data.pockets?.length && <EmptyState message="No pockets yet. Add one to earmark part of an account." />}
          <RecordList rows={data.pockets} label='pockets' text={p => [p.name, accountName(p.accountId)]} group={p => accountName(p.accountId)} amount={showSavings ? p => p.reservedAmount : undefined}>{page => page.map(pocket => <div className="ledger-row" key={pocket.id}>
            <SwapHoriz /><span><strong>{pocket.name}</strong><small>{accountName(pocket.accountId)} · reserved {showSavings ? money.format(pocket.reservedAmount) : '••••••'}</small></span>
            <Button size="small" onClick={() => { setMessage(''); setForm(pocket); setMode('pocket'); }}>Edit</Button>
            <Button size="small" onClick={() => { setMessage(''); setForm(pocket); setMode('pocket-delete'); }}>Delete</Button>
          </div>)}</RecordList>
          <Button size="small" disabled={!data.accounts.length} onClick={() => open('pocket')}>Add pocket</Button>
        </section>
        <section className="ledger-panel"><h2>Credit cards</h2>
          <p>Card purchases count as expenses and increase what you owe. Paying a card settles that debt from an account; payments are not expenses.</p>
          {!cards.length && <EmptyState message="No credit cards yet. Add one to track its limit and balance." />}
          <RecordList rows={cards} label='cards' text={c => [c.name]} group={c => toMinorUnits(c.outstanding) > 0n ? 'Outstanding' : 'Settled'} amount={c => c.outstanding}>{page => page.map(card => <div className="ledger-row" key={card.id}>
            <WalletOutlined /><span><strong>{card.name}</strong>
              <small>Limit {money.format(card.creditLimit)} · Outstanding {money.format(card.outstanding)} · Available {money.format(card.availableCredit)}</small></span>
            <Button size="small" onClick={() => { setMessage(''); setForm({ cardId: card.id, category: 'Food', amount: '', date: localDate() }); setMode('charge'); }}>Charge</Button>
            <Button size="small" disabled={toMinorUnits(card.outstanding) <= 0n} onClick={() => { setMessage(''); setForm({ cardId: card.id, accountId: data.accounts?.[0]?.id ?? '', amount: String(card.outstanding), date: localDate() }); setMode('pay'); }}>Pay</Button>
            <Button size="small" onClick={async () => { setMessage(''); try { setStatement(await apiService.get(`/credit-cards/${card.id}/statement`)); } catch (e) { setMessage(e.message); } }}>Statement</Button>
            <Button size="small" onClick={() => { setMessage(''); setForm({ cardId: card.id, kind: 'fee', amount: '', date: localDate(), notes: '' }); setMode('fee'); }}>Fee</Button>
            <Button size="small" onClick={() => { setMessage(''); setForm(card); setMode('card'); }}>Edit</Button>
            <Button size="small" onClick={() => { setMessage(''); setForm(card); setMode('card-delete'); }}>Delete</Button>
          </div>)}</RecordList>
          <Button size="small" onClick={() => open('card')}>Add credit card</Button>
          <Button size="small" onClick={() => { open('card'); setForm({ name: '', creditLimit: '', statementDay: 1, dueDay: 15, payLater: true }); }}>Add pay later</Button>
          {statement && <div style={{ marginTop: 8 }}>
            <strong>{statement.cardName} statement · {statement.cycleStart} → {statement.cycleEnd}</strong>
            <small style={{ display: 'block' }}>
              Opening {money.format(statement.openingOutstanding)} · Charges {money.format(statement.chargesInCycle)} · Payments {money.format(statement.paymentsInCycle)} · Closing {money.format(statement.closingOutstanding)} · Minimum due {money.format(statement.minimumDue)} by {statement.dueDate}
            </small>
            {statement.emiPlans?.length > 0 && <small style={{ display: 'block' }}>
              <RecordList label="EMI plans" rows={statement.emiPlans} text={p => [String(p.tenureMonths), 'months']} amount={p => p.installmentAmount}>{page => page.map(p => <div key={p.id}>{money.format(p.installmentAmount)} × {p.tenureMonths} months · Paid {money.format(p.paidAmount)}</div>)}</RecordList>
            </small>}
          </div>}
        </section>
        <section className="ledger-panel"><h2>Loans</h2>
          <p>Money you borrowed or lent, with principal and interest tracked separately. Only repayment interest counts toward spending or income.</p>
          {!loans.length && <EmptyState message="No loans yet. Add a borrowed or lent amount to track what is outstanding." />}
          <RecordList rows={loans} label='loans' text={l => [l.name, l.direction]} group={l => l.direction} date={l => l.nextDue} amount={l => l.outstandingPrincipal}>{page => page.map(loan => <div className="ledger-row" key={loan.id}>
            <WalletOutlined /><span><strong>{loan.name}</strong>
              <small>{loan.direction === 'borrowed' ? 'You borrowed' : 'You lent'} {money.format(loan.principalAmount)} · Outstanding {money.format(loan.outstandingPrincipal)}
                {toMinorUnits(loan.expectedEmi ?? 0) > 0n ? ` · EMI ${money.format(loan.expectedEmi)}` : ''}
                {loan.nextDue ? ` · Due ${loan.nextDue}` : ''}
                {toMinorUnits(loan.accruedInterestEstimate ?? 0) > 0n ? ` · Interest est. ${money.format(loan.accruedInterestEstimate)}` : ''}</small></span>
            <Button size="small" disabled={toMinorUnits(loan.outstandingPrincipal) <= 0n} onClick={() => { setMessage(''); setForm({ loanId: loan.id, accountId: loan.accountId ?? data.accounts?.[0]?.id ?? '', amount: String(loan.expectedEmi || loan.outstandingPrincipal), date: localDate() }); setMode('repay'); }}>Repay</Button>
            <Button size="small" onClick={() => { setMessage(''); setForm({ ...loan, accountId: loan.accountId ?? '', expectedEmi: loan.expectedEmi ?? '', nextDue: loan.nextDue ?? '' }); setMode('loan'); }}>Edit</Button>
            <Button size="small" onClick={() => { setMessage(''); setForm(loan); setMode('loan-delete'); }}>Delete</Button>
          </div>)}</RecordList>
          <Button size="small" onClick={() => open('loan')}>Add loan</Button>
        </section>
        <section className="ledger-panel"><h2>Balance adjustments</h2>
          <p>Signed corrections to one account&apos;s balance. They never count as income or expenses.</p>
          {!adjustments.length && <EmptyState message="No adjustments yet." />}
          <RecordList rows={adjustments} label='adjustments' text={a => !showSavings && data.accounts.some(x => x.id === a.accountId && x.kind === 'savings') ? ['Hidden'] : [accountName(a.accountId), a.notes]} date={a => a.date} amount={showSavings ? a => a.amount : undefined}>{page => page.map(adj => {
            const adjAccount = data.accounts.find(a => a.id === adj.accountId);
            const hideAdj = !showSavings && adjAccount?.kind === 'savings';
            return <div className="ledger-row" key={adj.id}>
              <WalletOutlined /><span><strong>{hideAdj ? '••••••' : accountName(adj.accountId)}</strong>
                <small>{adj.date}{!hideAdj && adj.notes ? ` · ${adj.notes}` : ''}</small></span>
              <strong>{hideAdj ? '••••••' : money.format(adj.amount)}</strong>
              <Button size="small" onClick={() => { setMessage(''); setForm(adj); setMode('adjustment'); }}>Edit</Button>
              <Button size="small" onClick={() => { setMessage(''); setForm(adj); setMode('adjustment-delete'); }}>Delete</Button>
            </div>;
          })}</RecordList>
          <Button size="small" disabled={!data.accounts.length} onClick={() => open('adjustment')}>Add adjustment</Button>
        </section>
        <section className="ledger-panel"><h2>Transfers</h2>
          {!transfers.length && <EmptyState message="No transfers yet." />}
          <RecordList rows={transfers} label='transfers' text={t => [accountName(t.fromAccountId), accountName(t.toAccountId)]} date={t => t.date} amount={showSavings ? t => t.amount : undefined}>{page => page.map(transfer => <div className="ledger-row" key={transfer.id}>
            <SwapHoriz /><span><strong>{accountName(transfer.fromAccountId)} → {accountName(transfer.toAccountId)}</strong><small>{transfer.date}</small></span>
            <strong>{!showSavings && isSavingsTransfer(transfer) ? '••••••' : money.format(transfer.amount)}</strong>
            <Button size="small" onClick={() => { setMessage(''); setForm(transfer); setMode('transfer'); }}>Edit</Button>
            <Button size="small" onClick={() => { setMessage(''); setForm(transfer); setMode('delete'); }}>Delete</Button>
          </div>)}</RecordList>
        </section>
      </div>
    </>}
    <Dialog open={Boolean(mode)} onClose={() => !pending && setMode('')} fullWidth maxWidth="xs">
      <form onSubmit={save}>
        <DialogTitle>{{ card: form.id ? 'Edit credit card or pay later' : form.payLater ? 'Add pay later' : 'Add credit card', 'account-delete': 'Delete account', 'card-delete': 'Delete credit card', charge: 'Record card purchase', pay: 'Pay credit card', loan: form.id ? 'Edit loan' : 'Add loan', 'loan-delete': 'Delete loan', repay: 'Record repayment' }[mode] || (mode === 'account' ? (form.id ? 'Edit account' : 'Add an account') : mode === 'pocket' ? (form.id ? 'Edit pocket' : 'Add pocket') : mode === 'pocket-delete' ? 'Delete pocket' : mode === 'transfer' ? (form.id ? 'Edit transfer' : 'Record a transfer') : mode === 'adjustment' ? (form.id ? 'Edit adjustment' : 'Add adjustment') : mode === 'adjustment-delete' ? 'Delete adjustment' : mode === 'fee' ? 'Post interest / fee' : 'Delete transfer')}</DialogTitle>
        <DialogContent><Stack spacing={2} sx={{ pt: 1 }}>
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
            {['fromAccountId', 'toAccountId'].map((name, index) => <TextField select required key={name} label={index ? 'To account' : 'From account'} name={name} value={form[name]} onChange={change}>
              {data.accounts.map(account => <MenuItem key={account.id} value={account.id}>{account.name}</MenuItem>)}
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
            <TextField required label="Card name" name="name" value={form.name} onChange={change} inputProps={{ maxLength: 80 }} helperText="A nickname such as HDFC Regalia. No card number is stored." />
            <TextField required label="Credit limit" name="creditLimit" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={form.creditLimit} onChange={change} />
            <TextField required label="Bill generated day (1–28)" helperText="Day of each month when your bill is generated." name="statementDay" type="number" inputProps={{ min: 1, max: 28, step: 1 }} value={form.statementDay} onChange={change} />
            <TextField required label="Bill due day (1–31)" helperText="Day of each month when payment is due." name="dueDay" type="number" inputProps={{ min: 1, max: 31, step: 1 }} value={form.dueDay} onChange={change} />
          </>}
          {mode === 'charge' && <>
            <TextField required label="Category" name="category" value={form.category} onChange={change} />
            <TextField required label="Amount" name="amount" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={form.amount} onChange={change} />
            <TextField required label="Date" name="date" type="date" value={form.date} onChange={change} InputLabelProps={{ shrink: true }} />
            <p>Counts as an expense and increases the card balance owed.</p>
          </>}
          {mode === 'pay' && <>
            <TextField select required label="Pay from account" name="accountId" value={form.accountId} onChange={change}>
              {data.accounts.map(account => <MenuItem key={account.id} value={account.id}>{account.name}</MenuItem>)}
            </TextField>
            <TextField required label="Amount" name="amount" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={form.amount} onChange={change} />
            <TextField required label="Date" name="date" type="date" value={form.date} onChange={change} InputLabelProps={{ shrink: true }} />
            <p>Settling the card is not a new expense; the funding account balance decreases.</p>
          </>}
          {mode === 'card-delete' && <p>Only cards with no outstanding balance and no charges or payments can be deleted.</p>}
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
          {mode === 'repay' && <>
            <TextField select required label="Through account" name="accountId" value={form.accountId} onChange={change}>
              {data.accounts.map(account => <MenuItem key={account.id} value={account.id}>{account.name}</MenuItem>)}
            </TextField>
            <TextField required label="Amount" name="amount" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={form.amount} onChange={change} helperText="Interest is estimated from the loan rate if you don’t split it." />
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
          {mode === 'loan-delete' && <p>Only loans with no repayments can be deleted.</p>}
          {mode === 'delete' && <p>Deleting this transfer will reverse its effect on both account balances.</p>}
        </Stack></DialogContent>
        <DialogActions><Button onClick={() => setMode('')} disabled={pending}>Cancel</Button><Button type="submit" variant="contained" disabled={pending}>{mode === 'delete' || mode === 'account-delete' || mode === 'pocket-delete' || mode === 'card-delete' || mode === 'loan-delete' || mode === 'adjustment-delete' ? 'Delete' : 'Save'}</Button></DialogActions>
      </form>
    </Dialog>
  </>;
}
