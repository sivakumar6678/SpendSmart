import PropTypes from 'prop-types';
import { Link } from 'react-router-dom';
import { useEffect, useState } from 'react';
import { Alert, Button, IconButton, Menu, MenuItem } from '@mui/material';
import {
  AccountBalanceOutlined, AccountBalanceWalletOutlined, Add, ArrowForward, CalculateOutlined,
  CreditCardOutlined, DeleteOutline, EditOutlined, ExpandLess, ExpandMore, MoreHoriz,
  PaidOutlined, PaymentsOutlined, SavingsOutlined,
  VisibilityOffOutlined, VisibilityOutlined, WalletOutlined,
} from '@mui/icons-material';
import { apiService } from '../../services/api';
import { localDate, money } from './ledger';
import { toMinorUnits } from './money';
import RecordList from './RecordList';
import LoadingIndicator from '../components/common/LoadingIndicator';
import './Accounts.css';

const accountIcons = { bank: AccountBalanceOutlined, cash: PaymentsOutlined, wallet: WalletOutlined, savings: SavingsOutlined };
const dates = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
const day = value => value ? dates.format(new Date(value + 'T12:00:00')) : '—';
const mask = <span aria-label="Savings hidden">••••••</span>;

export function Balances({ data, showSavings, toggle }) {
  const metrics = [
    [AccountBalanceWalletOutlined, 'Available balance', money.format(data.availableBalance), 'Excludes savings and reservations'],
    [SavingsOutlined, 'Reserved in pockets', showSavings ? money.format(data.reservedBalance) : mask, 'Set aside within accounts'],
    [AccountBalanceOutlined, 'Full balance', showSavings ? money.format(data.fullBalance) : mask, 'Includes savings and reservations'],
    [CalculateOutlined, 'Unassigned activity', money.format(data.unassignedBalance), 'Net entries without an account'],
  ];
  return <>
    <div className="account-summary">
      {metrics.map(([Icon, title, amount, detail]) => <article key={title}>
        <h2><Icon fontSize="small" />{title}</h2>
        <strong>{amount}</strong>
        <small>{detail}</small>
      </article>)}
    </div>
    <div className="account-privacy">
      <span>{showSavings ? 'Savings are visible until you hide them or the workspace locks.' : 'Savings balances are hidden.'}</span>
      <Button size="small" startIcon={showSavings ? <VisibilityOffOutlined /> : <VisibilityOutlined />} onClick={toggle}>
        {showSavings ? 'Hide savings' : 'Show savings balances'}
      </Button>
    </div>
  </>;
}
Balances.propTypes = { data: PropTypes.object.isRequired, showSavings: PropTypes.bool.isRequired, toggle: PropTypes.func.isRequired };

export function Actions({ name, edit, remove }) {
  const [anchor, setAnchor] = useState(null);
  const close = () => setAnchor(null);
  return <>
    <IconButton aria-label={'Manage ' + name} aria-haspopup="menu" aria-expanded={Boolean(anchor)}
      onClick={e => setAnchor(e.currentTarget)}><MoreHoriz /></IconButton>
    <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={close}>
      <MenuItem onClick={() => { close(); edit(); }}><EditOutlined fontSize="small" sx={{ mr: 1 }} />Edit</MenuItem>
      <MenuItem sx={{ color: 'error.main' }} onClick={() => { close(); remove(); }}><DeleteOutline fontSize="small" sx={{ mr: 1 }} />Delete</MenuItem>
    </Menu>
  </>;
}
Actions.propTypes = { name: PropTypes.string.isRequired, edit: PropTypes.func.isRequired, remove: PropTypes.func.isRequired };

export function AccountTile({ account, kind, showSavings, canTransfer, start }) {
  const Icon = accountIcons[account.kind] || WalletOutlined;
  const reserved = toMinorUnits(account.reservedBalance) > 0n;
  return <article className={'account-tile ' + account.kind}>
    <div className="account-identity">
      <span className="account-symbol"><Icon /></span>
      <div><small>{kind}</small><h3>{account.name}</h3></div>
      <Actions name={account.name} edit={() => start('account', account)} remove={() => start('account-delete', account)} />
    </div>
    <div className="account-value">
      <small>{showSavings ? 'Balance' : 'Available'}</small>
      <strong>{money.format(showSavings ? account.balance : account.availableAccountBalance)}</strong>
      {showSavings && reserved && <small>{money.format(account.reservedBalance)} reserved · {money.format(account.availableAccountBalance)} free</small>}
    </div>
    <footer>
      <Button component={Link} to={'/dashboard/history?accountId=' + account.id} endIcon={<ArrowForward />}>Activity</Button>
      {canTransfer && <Button onClick={() => start('transfer', { fromAccountId: account.id, toAccountId: '', date: localDate(), amount: '' })}>Transfer</Button>}
      <Button onClick={() => start('adjustment', { accountId: account.id, amount: '', date: localDate(), notes: '' })}>Adjust</Button>
    </footer>
  </article>;
}
AccountTile.propTypes = { account: PropTypes.object.isRequired, kind: PropTypes.string, showSavings: PropTypes.bool,
  canTransfer: PropTypes.bool, start: PropTypes.func.isRequired };

function Figures({ items }) {
  return <dl className="account-figures">
    {items.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
  </dl>;
}
Figures.propTypes = { items: PropTypes.array.isRequired };

function Statement({ card, accountName, accountId, start }) {
  const [bill, setBill] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    apiService.get('/credit-cards/' + card.id + '/statement')
      .then(data => { if (active) setBill(data); })
      .catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [card.id]);
  if (error) return <Alert severity="error">{error}</Alert>;
  if (!bill) return <LoadingIndicator label="Loading statement…" />;
  return <div className="account-detail">
    <h4>Statement · {day(bill.cycleStart)} – {day(bill.cycleEnd)}</h4>
    <Figures items={[
      ['Opening', money.format(bill.openingOutstanding)], ['Charges', money.format(bill.chargesInCycle)],
      ['Payments', money.format(bill.paymentsInCycle)], ['Closing', money.format(bill.closingOutstanding)],
      ['Original minimum', money.format(bill.minimumDue)], ['Due date', day(bill.dueDate)],
    ]} />
    <h4>Unbilled transactions</h4>
    {!bill.unbilled.length && <p>No activity since the last statement.</p>}
    <RecordList compact label="unbilled purchases" rows={bill.unbilled} text={t => [t.category]} date={t => t.date} amount={t => t.amount}>
      {page => page.map(t => <div className="account-line" key={t.id}>
        <span>{t.category}<small>{day(t.date)}</small></span><strong>{money.format(t.amount)}</strong>
        {toMinorUnits(t.amount) > 0n && !bill.emiPlans.some(p => p.transactionId === t.id) &&
          <Button onClick={() => start('emi', { cardId: card.id, transactionId: t.id, tenureMonths: 6, annualRate: '0', startDate: localDate() })}>Plan EMI</Button>}
      </div>)}
    </RecordList>
    <h4>Payment history</h4>
    {!bill.paymentHistory.length && <p>No payments yet.</p>}
    <RecordList compact label="card payments" rows={bill.paymentHistory} text={t => [accountName(t.accountId)]} date={t => t.date} amount={t => t.amount}>
      {page => page.map(t => <div className="account-line" key={t.id}>
        <span>{accountName(t.accountId)}{t.planId && ' · EMI'}<small>{day(t.date)}</small></span><strong>{money.format(t.amount)}</strong>
      </div>)}
    </RecordList>
    {bill.emiPlans.length > 0 && <h4>EMI plans</h4>}
    <RecordList compact label="EMI plans" rows={bill.emiPlans} text={p => [String(p.tenureMonths), 'months']} amount={p => p.installmentAmount}>
      {page => page.map(p => <div className="account-line" key={p.id}>
        <span>{money.format(p.installmentAmount)} × {p.tenureMonths} months
          <small>Paid {money.format(p.paidAmount)}{p.nextDue && ' · Next ' + day(p.nextDue)}</small></span>
        {p.nextDue && <Button onClick={() => start('pay', { cardId: card.id, planId: p.id, accountId, date: localDate(),
          amount: toMinorUnits(p.remainingAmount) < toMinorUnits(p.installmentAmount) ? p.remainingAmount : p.installmentAmount })}>Pay EMI</Button>}
      </div>)}
    </RecordList>
  </div>;
}

const debtProps = { start: PropTypes.func.isRequired, accountId: PropTypes.oneOfType([PropTypes.number, PropTypes.string]),
  accountName: PropTypes.func.isRequired };
Statement.propTypes = { ...debtProps, card: PropTypes.object.isRequired };

export function CreditAccount({ card, revision, ...actions }) {
  const [expanded, setExpanded] = useState(false);
  const { start, accountId } = actions;
  const limit = toMinorUnits(card.creditLimit);
  const outstanding = toMinorUnits(card.outstanding);
  const percent = limit > 0n ? Number(outstanding * 100n / limit) : 0;
  const payment = toMinorUnits(card.totalDue) > 0n ? card.totalDue : card.outstanding;
  return <article className="account-debt">
    <div className="account-identity">
      <span className="account-symbol"><CreditCardOutlined /></span>
      <div><small>{card.payLater ? 'Pay Later' : 'Credit card'}</small><h3>{card.name}</h3></div>
      <span className={'bill-status' + (card.status === 'Overdue' ? ' overdue' : '')}>{card.status}</span>
      <Actions name={card.name} edit={() => start('card', card)} remove={() => start('card-delete', card)} />
    </div>
    <div className="credit-card-figures">
      <div className="account-value">
        <small>Outstanding now</small><strong>{money.format(card.outstanding)}</strong>
        <progress aria-label="Credit used" max="100" value={Math.min(100, Math.max(0, percent))} />
        <small>{money.format(card.availableCredit)} available of {money.format(card.creditLimit)}</small>
      </div>
      <Figures items={[
        ['Billed on ' + day(card.billedDate), money.format(card.billedAmount)],
        ['Unbilled balance', money.format(card.unbilledAmount)],
        ['Minimum left', money.format(card.minimumDue)],
        ['Bill remaining', money.format(card.totalDue)],
        ['Due date', day(card.dueDate)],
        ['Credit limit', money.format(card.creditLimit)],
      ]} />
    </div>
    <footer>
      {!accountId && <small>Add an account to pay or plan this bill.</small>}
      <Button variant="contained" disabled={outstanding <= 0n || !accountId} onClick={() => start('pay', { cardId: card.id, accountId, amount: String(payment), date: localDate() })}>Pay</Button>
      <Button disabled={outstanding <= 0n || !accountId} onClick={() => start('plan-bill', { cardId: card.id, title: card.name + ' bill', amount: payment, plannedDate: toMinorUnits(card.totalDue) > 0n && card.dueDate > localDate() ? card.dueDate : localDate(), accountId })}>Plan bill</Button>
      <Button startIcon={<Add />} onClick={() => start('charge', { cardId: card.id, amount: '', category: 'Food', date: localDate() })}>Charge</Button>
      <Button onClick={() => start('fee', { cardId: card.id, kind: 'fee', amount: '', date: localDate(), notes: '' })}>Fee</Button>
      <Button aria-expanded={expanded} endIcon={expanded ? <ExpandLess /> : <ExpandMore />} onClick={() => setExpanded(!expanded)}>Statement</Button>
    </footer>
    {expanded && <Statement key={revision} card={card} {...actions} />}
  </article>;
}
CreditAccount.propTypes = { ...debtProps, card: PropTypes.object.isRequired, revision: PropTypes.number };

export function LoanAccount({ loan, start, accountId, accountName }) {
  const borrowed = loan.direction === 'borrowed';
  const payment = { loanId: loan.id, accountId: loan.accountId ?? accountId, date: localDate() };
  const activity = [...loan.repayments, ...loan.fees].sort((a,b) => b.date.localeCompare(a.date));
  return <article className="account-debt loan">
    <div className="account-identity">
      <span className="account-symbol"><PaidOutlined /></span>
      <div><small>{borrowed ? 'Borrowed' : 'Lent'}</small><h3>{loan.name}</h3></div>
      <Actions name={loan.name} edit={() => start('loan', { ...loan, accountId: loan.accountId ?? '', expectedEmi: loan.expectedEmi ?? '', nextDue: loan.nextDue ?? '' })}
        remove={() => start('loan-delete', loan)} />
    </div>
    <Figures items={[
      ['Outstanding principal', money.format(loan.outstandingPrincipal)], ['Original principal', money.format(loan.principalAmount)],
      ['Estimated interest', money.format(loan.accruedInterestEstimate)], ['Expected EMI', loan.expectedEmi ? money.format(loan.expectedEmi) : '—'],
      ['Next due', day(loan.nextDue)], ['Account', accountName(loan.accountId) || 'Unassigned'],
    ]} />
    <footer>
      <Button variant="contained" disabled={toMinorUnits(loan.outstandingPrincipal) <= 0n}
        onClick={() => start('repay', { ...payment, amount: toMinorUnits(loan.expectedEmi) > 0n ? loan.expectedEmi : loan.outstandingPrincipal })}>
        {borrowed ? 'Repay' : 'Record repayment'}
      </Button>
      {borrowed && <Button onClick={() => start('loan-fee', { ...payment, amount: '' })}>Paid fee</Button>}
    </footer>
    <details className="account-detail">
      <summary>Repayments ({loan.repayments.length}) and fees ({loan.fees.length})</summary>
      {!activity.length && <p>No payments recorded yet.</p>}
      <RecordList compact label="loan activity" rows={activity} date={r => r.date} amount={r => r.amount} text={r => [accountName(r.accountId), r.principal ? 'Repayment' : 'Fee']}>
        {page => page.map(r => <div className="account-line" key={String(r.principal) + '-' + r.id}>
          <span>{accountName(r.accountId)}<small>{day(r.date)}</small></span>
          {r.principal ? <strong>Principal {money.format(r.principal)} · Interest {money.format(r.interest)}</strong> : <strong>Fee {money.format(r.amount)}</strong>}
        </div>)}
      </RecordList>
    </details>
  </article>;
}
LoanAccount.propTypes = { ...debtProps, loan: PropTypes.object.isRequired };
