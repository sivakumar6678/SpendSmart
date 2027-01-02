import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, Tab, Tabs, TextField,
} from '@mui/material';
import { Add, DeleteOutlined, EditOutlined, CalendarMonthOutlined, ReceiptLongOutlined } from '@mui/icons-material';
import { useAppContext } from '../context/dashboardContext';
import { apiService } from '../../services/api';
import { localDate, money } from './ledger';
import { toMinorUnits } from './money';
import AccountSelect from './AccountSelect';
import RecordList from './RecordList';
import FinancialCalendar from './FinancialCalendar';
import EmptyState from '../components/common/EmptyState';
import LoadingIndicator from '../components/common/LoadingIndicator';
import ConfirmDialog from '../components/common/ConfirmDialog';
import { expenseCategories, withCustomOptions } from '../utils/categoryOptions';

function usePlanningData(endpoint, revision) {
  const [result, setResult] = useState(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!endpoint) return;
    let active = true;
    apiService.get(endpoint)
      .then(data => { if (active) setResult({ endpoint, data }); })
      .catch(error => { if (active) setResult({ endpoint, error: error.message }); });
    return () => { active = false; };
  }, [endpoint, revision, attempt]);
  const retry = () => { setResult(null); setAttempt(n => n + 1); };
  return { ...(result?.endpoint === endpoint ? result : {}), retry };
}

export default function PlannedExpenses() {
  const { revision, wallet } = useAppContext();
  const today = localDate();
  const [params, setParams] = useSearchParams();
  const view = params.get('view') === 'calendar' ? 'calendar' : 'plans';
  const setView = value => setParams({ view: value });
  const [period, setPeriod] = useState(today.slice(0, 7));
  const [selected, setSelected] = useState('');
  const [year, month] = period.split('-');
  const list = usePlanningData('/planned-expenses', revision);
  const calendar = usePlanningData('/calendar?month=' + month + '&year=' + year, revision);
  const plans = list.data?.planned ?? [];
  const byId = new Map(plans.map(plan => [plan.id, plan]));
  const pending = plans.filter(plan => plan.status === 'planned' && !plan.needsReview);
  const [message, setMessage] = useState('');
  const [notice, setNotice] = useState(null);
  const [form, setForm] = useState(null);
  const cardPlan = form?.needsCard || Boolean(form?.cardId);
  const credit = usePlanningData(cardPlan ? '/credit-cards' : null, revision);
  const selectedCard = credit.data?.cards.find(card => card.id === form?.cardId);
  const paymentLimit = selectedCard && (toMinorUnits(selectedCard.totalDue) > 0n ? selectedCard.totalDue : selectedCard.outstanding);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(null);
  const selectDate = date => {
    if (date) setPeriod(date.slice(0, 7));
    setSelected(date);
  };
  const openPlan = (date, plan) => {
    setMessage('');
    setNotice(null);
    setForm(plan ? { ...plan, accountId: plan.accountId ?? '', notes: plan.needsCard ? '' : plan.notes ?? '' } :
      { title: '', category: 'Food', amount: '', plannedDate: date, accountId: '', notes: '' });
  };
  const change = event => setForm(old => ({ ...old, [event.target.name]: event.target.value }));
  const save = async event => {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setMessage('');
    try {
      const saved = form.id ? await apiService.planned.update(form.id, form) : await apiService.planned.add(form);
      selectDate(saved.plannedDate);
      setNotice({ text: saved.title + ' planned for ' + saved.plannedDate + '.', date: saved.plannedDate });
      setForm(null);
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  };

  const act = async (plan, action) => {
    if (busy) return;
    setMessage('');
    setNotice(null);
    setBusy(true);
    try {
      const result = await apiService.planned[action](plan.id);
      setNotice({ text: action === 'confirm' ? (result.cardPaymentId ? 'Card payment recorded.' : plan.title + ' recorded in Expenses.') :
        action === 'cancel' ? 'Plan cancelled.' : 'Plan deleted.', transactionId: result.transactionId });
    } catch (error) {
      setMessage(error.message);
      if (error.status === 409) {
        list.retry();
        calendar.retry();
      }
    } finally {
      setBusy(false);
      setConfirming(null);
    }
  };

  const showInCalendar = date => { selectDate(date); setView('calendar'); };
  const renderPlan = plan => {
    const account = wallet?.accounts.find(a => a.id === plan.accountId);
    return <article className="planning-row" key={plan.id}>
      <span>
        <strong>{plan.title}</strong>
        <small>{[plan.plannedDate, plan.cardName || plan.category, account?.kind === 'savings' ? 'Savings' : account?.name].filter(Boolean).join(' · ')}</small>
        {plan.notes && !plan.needsCard && <small>{plan.notes}</small>}
        {plan.needsCard && <small>Edit this reminder to choose the card to pay.</small>}
        {plan.needsReview && !plan.needsCard && <small>The bill changed. Review the amount or cancel this plan.</small>}
        {plan.cardId && !plan.isCardBill && plan.status === 'planned' && plan.plannedDate > today &&
          <small>Record on the payment date or edit the date to pay earlier.</small>}
      </span>
      <span className="planning-value">
        <strong>{money.format(plan.amount)}</strong>
        <small className={'plan-state ' + plan.status}>{plan.isCardBill ? 'card bill' : plan.cardPaymentId ? 'paid' : plan.cardId && plan.status === 'planned' ? 'card payment' : plan.status}</small>
      </span>
      {plan.status === 'planned' && plan.isCardBill && <div className="ledger-controls">
        <Button component={Link} size="small" variant="contained" to={'/dashboard/accounts?view=cards'}>Open card</Button>
        {view === 'plans' && <Button size="small" onClick={() => showInCalendar(plan.plannedDate)}>View date</Button>}
      </div>}
      {plan.status === 'planned' && !plan.isCardBill && <div className="ledger-controls">
        <Button size="small" variant="contained" disabled={busy || plan.needsReview || plan.needsCard || Boolean(plan.cardId && plan.plannedDate > today)}
          onClick={() => setConfirming({ plan, action: 'confirm' })}>{plan.cardId ? 'Record payment' : 'Confirm'}</Button>
        <Button size="small" startIcon={<EditOutlined />} disabled={busy} onClick={() => openPlan(plan.plannedDate, plan)}>Edit</Button>
        {view === 'plans' && <Button size="small" onClick={() => showInCalendar(plan.plannedDate)}>View date</Button>}
        <Button size="small" disabled={busy} onClick={() => setConfirming({ plan, action: 'cancel' })}>Cancel plan</Button>
        <Button size="small" color="error" disabled={busy} aria-label={'Delete ' + plan.title} onClick={() => setConfirming({ plan, action: 'delete' })}><DeleteOutlined /></Button>
      </div>}
      {plan.status === 'confirmed' && (plan.cardPaymentId ?
        <Button component={Link} to="/dashboard/accounts?view=cards">View cards</Button> : plan.transactionId ?
        <Button component={Link} to={'/dashboard/expenses?entry=' + plan.transactionId}>View expense</Button> :
        <small>Expense no longer available</small>)}
    </article>;
  };

  return <>
    <header className="history-header">
      <div><h1>Expense planning</h1><p>Confirm purchases to record spending. Card payments reduce your debt and bank balance.</p></div>
      <div className="ledger-controls">
        <Button component={Link} to="/dashboard/expenses">Expenses</Button>
        <Button startIcon={<Add />} variant="contained" onClick={() => openPlan(view === 'calendar' ?
          selected || (today.startsWith(period) ? today : period + '-01') : today)}>Plan expense</Button>
      </div>
    </header>
    <Tabs className="history-view-tabs planning-tabs" value={view} onChange={(_, value) => setView(value)} aria-label="Planning views">
      <Tab id="plans-tab" aria-controls="plans-panel" value="plans" label="Planned expenses" icon={<ReceiptLongOutlined />} iconPosition="start" />
      <Tab id="calendar-tab" aria-controls="calendar-panel" value="calendar" label="Calendar" icon={<CalendarMonthOutlined />} iconPosition="start" />
    </Tabs>
    {notice && <Alert severity="success" onClose={() => setNotice(null)} sx={{ mb: 2 }}>
      {notice.text}
      {notice.date && view === 'plans' && <Button size="small" onClick={() => showInCalendar(notice.date)}>View in calendar</Button>}
      {notice.transactionId && <Button size="small" component={Link} to={'/dashboard/expenses?entry=' + notice.transactionId}>View expense</Button>}
    </Alert>}
    {!form && message && <Alert severity="error" sx={{ mb: 2 }}>{message}</Alert>}
    {list.error && <Alert severity="error" action={<Button onClick={list.retry}>Retry</Button>}>{list.error}</Alert>}
    <div role="tabpanel" id="plans-panel" aria-labelledby="plans-tab" hidden={view !== 'plans'}>
      {list.data ? <section className="ledger-panel">
        <div className="planning-toolbar">
          <h2>Planned expenses</h2>
          <span>{pending.length} pending · <strong>{money.format(pending.reduce((sum, plan) => sum + toMinorUnits(plan.amount), 0n))}</strong></span>
        </div>
        {!plans.length && <EmptyState message="Add an expected purchase or bill to see it in your calendar." />}
        <RecordList rows={plans} label="plans" text={p => [p.title, p.cardName, p.category, p.notes, p.status]}
          date={p => p.plannedDate} group={p => p.status} filterLabel="Plan status" amount={p => p.amount}>
          {page => page.map(renderPlan)}
        </RecordList>
      </section> : !list.error && <LoadingIndicator label="Loading plans" />}
    </div>
    <div role="tabpanel" id="calendar-panel" aria-labelledby="calendar-tab" hidden={view !== 'calendar'}>
      <FinancialCalendar period={period} selected={selected} onSelect={selectDate}
        onMonth={value => { setPeriod(value); setSelected(''); }} onAdd={openPlan}
        calendar={calendar.data} error={calendar.error} retry={calendar.retry}
        renderPlan={id => {
          const plan = byId.get(id);
          return plan?.status === 'planned' ? renderPlan(plan) : null;
        }} />
    </div>

    <Dialog open={Boolean(form)} onClose={() => !busy && setForm(null)} fullWidth maxWidth="xs">
      {form && <form onSubmit={save}>
        <DialogTitle>{cardPlan ? 'Edit card payment' : form.id ? 'Edit planned expense' : 'Plan an expense'}</DialogTitle>
        <DialogContent><Stack spacing={2} sx={{ pt: 1 }}>
          {message && <Alert severity="error">{message}</Alert>}
          <TextField required autoFocus label="Title" name="title" value={form.title} onChange={change} inputProps={{ maxLength: 120 }} />
          {credit.error && <Alert severity="error" action={<Button onClick={credit.retry}>Retry</Button>}>{credit.error}</Alert>}
          {cardPlan ? <TextField select required label="Card or Pay Later" name="cardId" value={form.cardId ?? ''}
            disabled={!form.needsCard || !credit.data} onChange={change}>
            {(credit.data?.cards ?? []).map(card => <MenuItem key={card.id} value={card.id}>{card.name}</MenuItem>)}
          </TextField> : <TextField select required label="Category" name="category" value={form.category} onChange={change}>
            {withCustomOptions(expenseCategories, form.category).map(category => <MenuItem key={category} value={category}>{category}</MenuItem>)}
          </TextField>}
          <TextField required label="Amount" name="amount" type="number"
            inputProps={{ min: '0.01', step: '0.01', max: paymentLimit }} value={form.amount} onChange={change}
            helperText={selectedCard && (toMinorUnits(paymentLimit) > 0n ?
              'Maximum payment ' + money.format(paymentLimit) : 'Balance cleared. Cancel this plan.')} />
          <TextField required label="Planned date" name="plannedDate" type="date" inputProps={{ min: '1900-01-01', max: '9997-12-31' }} value={form.plannedDate} onChange={change} InputLabelProps={{ shrink: true }} />
          {cardPlan ? <TextField required select label="Pay from account" name="accountId" value={form.accountId} onChange={change}>
            {(wallet?.accounts ?? []).map(account => <MenuItem key={account.id} value={account.id}>{account.name}</MenuItem>)}
          </TextField> : <AccountSelect value={form.accountId} onChange={change} />}
          <TextField label="Notes (optional)" name="notes" value={form.notes || ''} onChange={change} inputProps={{ maxLength: 255 }} multiline rows={2} />
          <p>{cardPlan ? 'Recording this payment later reduces the card balance and debits the selected account.' :
            'Confirming later creates one real expense on this date. Planning alone changes no totals.'}</p>
        </Stack></DialogContent>
        <DialogActions>
          <Button onClick={() => setForm(null)} disabled={busy}>Cancel</Button>
          <Button type="submit" variant="contained" disabled={busy || (cardPlan && (!selectedCard || !form.accountId || toMinorUnits(paymentLimit) <= 0n))}>{busy ? 'Saving…' : 'Save plan'}</Button>
        </DialogActions>
      </form>}
    </Dialog>

    <ConfirmDialog
      open={Boolean(confirming)}
      onClose={() => !busy && setConfirming(null)}
      onConfirm={() => act(confirming.plan, confirming.action)}
      pending={busy}
      title={confirming?.action === 'confirm' ? (confirming.plan.cardId ? 'Record card payment?' : 'Confirm planned expense?')
        : confirming?.action === 'cancel' ? 'Cancel this plan?'
        : 'Delete this plan?'}
      content={confirming?.action === 'confirm'
        ? confirming.plan.cardId
          ? `Record a payment of ${money.format(confirming.plan.amount)} to ${confirming.plan.cardName} from ${wallet?.accounts.find(a => a.id === confirming.plan.accountId)?.name || 'the selected account'} on ${confirming.plan.plannedDate}?`
          : `Create a real ${money.format(confirming.plan.amount)} expense on ${confirming.plan.plannedDate}?`
        : confirming?.action === 'cancel'
          ? 'This forecast will be marked cancelled and creates no transaction.'
          : 'This draft plan will be removed permanently.'}
      confirmLabel={confirming?.action === 'confirm' ? (confirming.plan.cardId ? 'Record payment' : 'Confirm expense')
        : confirming?.action === 'cancel' ? 'Cancel plan' : 'Delete'}
      destructive={confirming?.action !== 'confirm'}
    />
  </>;
}
