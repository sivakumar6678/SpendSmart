import { useAppContext } from '../context/dashboardContext';
import RecordList from './RecordList';
import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import PropTypes from 'prop-types';
import {
  Alert, Button, FormControlLabel, MenuItem, Stack, Switch, Table, TableBody,
  TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { apiService } from '../../services/api';
import { money, localDate, inclusivePeriodEnd } from './ledger';
import EmptyState from '../components/common/EmptyState';
import LoadingIndicator from '../components/common/LoadingIndicator';

// Checkpoint 4.1: period-aware analytics aggregates (actuals only).
// Presets: daily/weekly/monthly/quarterly/yearly/salary/custom range.
// AUDIT-R4: salary uses the per-user salary day from Settings;
// debt/net-worth figures are as of period end, with today's snapshot
// shown separately. Savings figures stay hidden unless requested.
const PRESETS = [
  ['daily', 'Daily'], ['weekly', 'Weekly (Mon–Sun)'], ['monthly', 'Monthly'],
  ['quarterly', 'Quarterly'], ['yearly', 'Yearly'], ['salary', 'Salary cycle'], ['custom', 'Custom range'],
];
const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

const breakdownRowShape = {
  label: PropTypes.string,
  amount: PropTypes.oneOfType([PropTypes.number, PropTypes.string]),
  count: PropTypes.number,
};

function BreakdownTable({ title, rows, onPick, history }) {
  const list = rows ?? [];
  return <section className="ledger-panel">
    <h2>{title}</h2>
    {!list.length && <EmptyState message="No data in this period." />}
    {!!list.length && <RecordList rows={list} label={title} text={r => [r.label]} amount={r => r.amount}>{page => <div className="record-table"><Table size="small">
      <TableHead><TableRow><TableCell>Label</TableCell><TableCell align="right">Amount</TableCell><TableCell align="right">Entries</TableCell></TableRow></TableHead>
      <TableBody>
        {page.map(row => <TableRow key={row.label} onClick={onPick ? () => onPick(row) : undefined}
            style={onPick ? { cursor: 'pointer' } : undefined}>
          <TableCell>
            {onPick ? <Button size="small" onClick={event => { event.stopPropagation(); onPick(row); }}>{row.label}</Button> : row.label}
            {history && <Link className="report-link" onClick={event => event.stopPropagation()} to={history(row)}>Transactions</Link>}
          </TableCell>
          <TableCell align="right">{money.format(row.amount)}</TableCell>
          <TableCell align="right">{row.count}</TableCell>
        </TableRow>)}
      </TableBody>
    </Table></div>}</RecordList>}
  </section>;
}

BreakdownTable.propTypes = {
  title: PropTypes.string,
  rows: PropTypes.arrayOf(PropTypes.shape(breakdownRowShape)),
  onPick: PropTypes.func, history: PropTypes.func,
};

export default function Analytics() {
  const { revision } = useAppContext();
  const navigate = useNavigate();
  const today = new Date();
  const [preset, setPreset] = useState('monthly');
  const [month, setMonth] = useState(today.getMonth() + 1);
  const [year, setYear] = useState(today.getFullYear());
  const [anchor, setAnchor] = useState(localDate());
  const [startDate, setStartDate] = useState(localDate());
  const [endDate, setEndDate] = useState(localDate());
  const [includeSavings, setIncludeSavings] = useState(false);
  // Phase 4.2–4.5: comparison + drill-down + widget visibility.
  const [compare, setCompare] = useState(false);
  const [drillCategory, setDrillCategory] = useState(null);
  const [drillSource, setDrillSource] = useState(null);
  const WIDGET_KEY = 'spendsmart-analytics-widgets';
  const [hiddenWidgets, setHiddenWidgets] = useState(() => {
    try { return new Set(JSON.parse(localStorage.getItem(WIDGET_KEY) || '[]')); }
    catch { return new Set(); }
  });
  const toggleWidget = id => setHiddenWidgets(prev => {
    const next = new Set(prev);
    if (next.has(id)) next.delete(id); else next.add(id);
    try { localStorage.setItem(WIDGET_KEY, JSON.stringify([...next])); } catch { /* best-effort */ }
    return next;
  });
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [reload, setReload] = useState(0);

  const periodQuery = useCallback(() => {
    const base = new URLSearchParams({ preset, month: String(month), year: String(year), includeSavings: includeSavings ? '1' : '0' });
    if (preset === 'daily' || preset === 'weekly' || preset === 'salary') base.set('date', anchor);
    if (preset === 'custom') { base.set('start', startDate); base.set('end', endDate); }
    if (compare) base.set('compare', 'previous');
    base.set('drilldown', '1');
    return base.toString();
  }, [preset, month, year, anchor, startDate, endDate, includeSavings, compare]);

  const load = useCallback(async active => {
    try {
      const result = await apiService.get(`/analytics?${periodQuery()}`);
      if (!active()) return;
      setData(result);
      setError('');
    } catch (loadError) {
      if (!active()) return;
      setError(loadError.message);
      setData(null);
    } finally {
      if (active()) setLoading(false);
    }
  }, [periodQuery]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    load(() => active);
    return () => { active = false; };
  }, [load, revision, reload]);

  const transactions = (type, field) => row => '/dashboard/history?' + new URLSearchParams({
    start: data.start, end: inclusivePeriodEnd(data.endExclusive), type, [field]: row.label,
  });

  return <>
    <header className="ledger-heading">
      <div><h1>Analytics</h1><p>Actual recorded income and spending for any period. Forecasts never appear here.</p></div>
    </header>
    <div className="ledger-controls" style={{ marginBottom: 16, flexWrap: 'wrap' }}>
      <TextField select size="small" label="Period" value={preset} onChange={e => setPreset(e.target.value)}>
        {PRESETS.map(([value, label]) => <MenuItem key={value} value={value}>{label}</MenuItem>)}
      </TextField>
      {(preset === 'daily' || preset === 'weekly' || preset === 'salary') && (
        <TextField size="small" type="date" label="Date" value={anchor}
          onChange={e => setAnchor(e.target.value)} InputLabelProps={{ shrink: true }} />
      )}
      {(preset === 'monthly' || preset === 'quarterly' || preset === 'yearly') && <>
        <TextField select size="small" label="Month" value={month} onChange={e => setMonth(Number(e.target.value))}>
          {Array.from({ length: 12 }, (_, i) => (
            <MenuItem key={i + 1} value={i + 1}>{new Date(0, i).toLocaleString('en-US', { month: 'long' })}</MenuItem>
          ))}
        </TextField>
        <TextField size="small" label="Year" type="number" value={year} onChange={e => setYear(Number(e.target.value))} inputProps={{ min: 1900, max: 9998 }} />
      </>}
      {preset === 'custom' && <>
        <TextField size="small" type="date" label="From" value={startDate} onChange={e => setStartDate(e.target.value)} InputLabelProps={{ shrink: true }} />
        <TextField size="small" type="date" label="To" value={endDate} onChange={e => setEndDate(e.target.value)} InputLabelProps={{ shrink: true }} />
      </>}
      <FormControlLabel label="Include savings figures"
        control={<Switch checked={includeSavings} onChange={e => setIncludeSavings(e.target.checked)} />} />
      {/* Phase 4.3: compare with the preceding equal window. */}
      <FormControlLabel label="Compare to previous period"
        control={<Switch checked={compare} onChange={e => setCompare(e.target.checked)} />} />
      <Button variant="contained" disabled={loading} onClick={() => setReload(value => value + 1)}>Refresh</Button>
      {/* Phase 4.5 (user decision): CSV per domain. Savings amounts stay
          masked unless savings figures are included above. */}
      <span>
        {['transactions', 'income', 'budgets', 'goals', 'cards', 'loans', 'accounts'].map(domain => (
          <Button key={domain} size="small" onClick={() => apiService.download(`/exports/${domain}.csv?includeSavings=${includeSavings ? '1' : '0'}`, domain + '.csv').catch(e => setError(e.message))}>
            {domain} CSV
          </Button>
        ))}
      </span>
      {/* Phase 4.5 widgets: show/hide, persisted per browser. */}
      <span>
        {['patterns', 'wallets', 'debt', 'goals'].map(id => (
          <Button key={id} size="small" onClick={() => toggleWidget(id)}>
            {hiddenWidgets.has(id) ? `Show ${id}` : `Hide ${id}`}
          </Button>
        ))}
      </span>
    </div>

    {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
    {loading && <LoadingIndicator label="Loading analytics…" />}
    {!loading && data && <>
      {!data.complete && <Alert severity="info" sx={{ mb: 2 }}>
        This period is still in progress or extends beyond today, so totals are partial.
        Custom ranges compare unequal lengths — check the day count before comparing.
      </Alert>}
      <div className="ledger-metrics">
        <section className="ledger-panel ledger-balance"><h2>Net</h2><strong>{money.format(data.totals.net)}</strong>
          <p>{data.start} → {inclusivePeriodEnd(data.endExclusive)} ({data.days} days{data.complete ? '' : ', incomplete'})</p></section>
        <section className="ledger-panel"><h2>Income</h2><strong>{money.format(data.totals.income)}</strong><p>Recorded in period</p></section>
        <section className="ledger-panel"><h2>Expenses</h2><strong>{money.format(data.totals.expenses)}</strong>
          <p>Essential {money.format(data.essentialTotal)} · Optional {money.format(data.optionalTotal)}</p></section>
        <section className="ledger-panel"><h2>Net worth (period end)</h2><strong>{money.format(data.netWorth.net)}</strong>
          <p>Assets {money.format(data.netWorth.assets)} − liabilities {money.format(data.netWorth.liabilities)}{data.netWorth.includesSavingsAccounts ? '' : ' (savings accounts excluded)'}</p>
          {data.current && <p>Today: net {money.format(data.current.netWorth)} · card {money.format(data.current.cardOutstanding)} · debt {money.format(data.current.debtPrincipal)}</p>}</section>
      </div>

      <div className="ledger-columns">
        <section className="ledger-panel"><h2>Cash movement</h2>
          <strong>{money.format(data.cashFlow.net)} net</strong>
          <p>In {money.format(data.cashFlow.inflow)} · Out {money.format(data.cashFlow.outflow)}</p>
          <p>Includes card payments of {money.format(data.cashFlow.cardPayments)} and loan principal paid of {money.format(data.cashFlow.principalRepaid)}. Transfers cancel out.</p>
          <p>Separate balance adjustments {money.format(data.cashFlow.adjustments)}</p>
        </section>
        <section className="ledger-panel"><h2>Debt movement</h2>
          <strong>{money.format(data.cashFlow.debtChange)} change</strong>
          <p>Opening {money.format(data.openingDebt)} · Closing {money.format(data.netWorth.liabilities)}</p>
          <p>New borrowing {money.format(data.cashFlow.borrowed)} · Net card charges {money.format(data.cashFlow.cardCharges)}</p>
        </section>
        {data.budgets.length > 0 && <section className="ledger-panel"><h2>Budget performance</h2>
          <p>Full budget windows overlapping this period</p>
          <RecordList label="budgets" rows={data.budgets} text={r => [r.category, r.eventLabel]} amount={r => r.spent}>{page => page.map(r => <div key={r.id} className="ledger-row"><span>{r.eventLabel || r.category || 'Total'} {r.subcategory}<small>{r.periodStart} – {inclusivePeriodEnd(r.periodEnd)}</small></span><strong>{money.format(r.spent)} / {money.format(r.effectiveAmount)}</strong></div>)}</RecordList>
        </section>}
        <BreakdownTable title="Expenses by category"  rows={data.categories} history={transactions('spending', 'label')}
          onPick={row => setDrillCategory(prev => prev === row.label ? null : row.label)} />
        <BreakdownTable title="Income by source" rows={data.incomeSources} history={transactions('earnings', 'label')}
          onPick={row => setDrillSource(prev => prev === row.label ? null : row.label)} />
        <BreakdownTable title="Expenses by payment method" rows={data.paymentMethods} history={transactions('spending', 'method')} />
        <BreakdownTable title="Income by payment method" rows={data.incomeMethods} history={transactions('earnings', 'method')} />
      </div>

      {/* Phase 4.2 drill-down: subcategory level, then transactions. */}
      {drillCategory && data.drilldown?.expenseSubcategories?.[drillCategory] && (
        <BreakdownTable
          title={`Subcategories of ${drillCategory} (click a subcategory) — unclassified = no subcategory`}
          rows={data.drilldown.expenseSubcategories[drillCategory]}
          onPick={row => {
            if (!row.subcategoryId) return;
            navigate(`/dashboard/history?subcategory=${row.subcategoryId}&type=purchases&start=${data.start}&end=${inclusivePeriodEnd(data.endExclusive)}`);
          }}
        />)}
      {drillSource && data.drilldown?.incomeSubcategories?.[drillSource] && (
        <BreakdownTable
          title={`Subcategories of ${drillSource} (click a subcategory) — unclassified = no subcategory`}
          rows={data.drilldown.incomeSubcategories[drillSource]}
          onPick={row => {
            if (!row.subcategoryId) return;
            navigate(`/dashboard/history?subcategory=${row.subcategoryId}&type=income&start=${data.start}&end=${inclusivePeriodEnd(data.endExclusive)}`);
          }}
        />)}
      {(drillCategory || drillSource) && <Typography variant="caption" color="text.secondary">
        Use Transactions on the parent row to see the full breakdown including any loan interest.
      </Typography>}

      {/* Phase 4.3 comparison vs previous equal window. */}
      {data.comparison && <section className="ledger-panel">
        <h2>Compared with previous period ({data.comparison.previousStart} → {inclusivePeriodEnd(data.comparison.previousEndExclusive)})</h2>
        {data.comparison.unequal && <Alert severity="info" sx={{ mb: 1 }}>
          Completeness differs between the two windows — deltas compare a finished window with a partial one.
        </Alert>}
        <Typography variant="body2">
          Income {money.format(data.comparison.previousTotals.income)} → {money.format(data.totals.income)} (Δ {money.format(data.comparison.deltas.income)}) ·
          Expenses {money.format(data.comparison.previousTotals.expenses)} → {money.format(data.totals.expenses)} (Δ {money.format(data.comparison.deltas.expenses)}) ·
          Net Δ {money.format(data.comparison.deltas.net)}
        </Typography>
        {[
          ['Category', data.comparison.categoryDeltas, 'spending'],
          ['Source', data.comparison.sourceDeltas, 'earnings'],
        ].map(([title, rows, type]) => <RecordList key={type} rows={rows} label={title.toLowerCase() + ' changes'}
          text={r => [r.label]} amount={r => r.delta}>{page => <div className="record-table"><Table size="small">
          <TableHead><TableRow><TableCell>{title}</TableCell><TableCell align="right">Previous</TableCell><TableCell align="right">Current</TableCell><TableCell align="right">Δ</TableCell></TableRow></TableHead>
          <TableBody>
            {page.map(row => <TableRow key={row.label}>
              <TableCell>{row.label}</TableCell>
              <TableCell align="right"><Link to={'/dashboard/history?' + new URLSearchParams({
                type, label: row.label, start: data.comparison.previousStart, end: inclusivePeriodEnd(data.comparison.previousEndExclusive),
              })}>{money.format(row.previous)}</Link></TableCell>
              <TableCell align="right"><Link to={transactions(type, 'label')(row)}>{money.format(row.current)}</Link></TableCell>
              <TableCell align="right">{money.format(row.delta)}</TableCell>
            </TableRow>)}
          </TableBody>
        </Table></div>}</RecordList>)}
      </section>}

      {!hiddenWidgets.has('patterns') && <section className="ledger-panel">
        <h2>Patterns</h2>
        <Stack spacing={1}>
          <Typography variant="body2">
            Weekday spend: {data.weekdayPattern.map((row, i) => `${WEEKDAYS[i]} ${money.format(row.amount)}`).join(' · ')}
          </Typography>
          <Typography variant="body2">
            Recurring {money.format(data.recurringTotal)} · One-time {money.format(data.oneTimeTotal)} ·
            Essential {money.format(data.essentialTotal)} · Optional {money.format(data.optionalTotal)}
          </Typography>
        </Stack>
      </section>}

      <div className="ledger-columns">
        {!hiddenWidgets.has('wallets') && <section className="ledger-panel">
          <h2>Wallets</h2>
          {!data.wallets.length && <EmptyState message="No accounts yet." />}
          <RecordList rows={data.wallets} label='wallets' text={r => [r.name, r.kind]} group={r => r.kind} amount={r => r.balance}>{page => page.map(wallet => <div className="ledger-row" key={wallet.id}>
            <span><strong>{wallet.name}</strong><small>{wallet.kind}</small></span>
            <strong>{wallet.balance === null ? 'Hidden (savings)' : money.format(wallet.balance)}</strong>
          </div>)}</RecordList>
          {data.reservedBalance !== null && <Typography variant="body2" sx={{ mt: 1 }}>
            Reserved in pockets: {money.format(data.reservedBalance)}
          </Typography>}
        </section>}
        {!hiddenWidgets.has('debt') && <section className="ledger-panel">
          <h2>Debt</h2>
          <Typography variant="body2">
            Card outstanding {money.format(data.totalCardOutstanding)} of {money.format(data.totalCreditLimit)} limit ·
            Loan principal owed {money.format(data.debtPrincipal)} · Interest repaid {money.format(data.debtInterestRepaid)}
          </Typography>
          <RecordList rows={data.creditCards} label='cards' text={r => [r.name]} amount={r => r.outstanding}>{page => page.map(card => <div className="ledger-row" key={card.id}>
            <span><strong>{card.name}</strong><small>Available {money.format(card.availableCredit)}</small></span>
            <strong>{money.format(card.outstanding)}</strong>
          </div>)}</RecordList>
          <RecordList rows={data.loans} label='loans' text={r => [r.name, r.direction]} group={r => r.direction} amount={r => r.outstandingPrincipal}>{page => page.map(loan => <div className="ledger-row" key={loan.id}>
            <span><strong>{loan.name}</strong><small>{loan.direction} · repaid principal {money.format(loan.repaidPrincipal)}</small></span>
            <strong>{money.format(loan.outstandingPrincipal)}</strong>
          </div>)}</RecordList>
        </section>}
      </div>

      {!hiddenWidgets.has('goals') && data.goals !== null && <section className="ledger-panel">
        <h2>Saving goals</h2>
        <Typography variant="body2" sx={{ mb: 1 }}>Contributions approved in this period: {money.format(data.savingsContributions ?? 0)}</Typography>
        {!data.goals.length && <EmptyState message="No saving goals yet." />}
        <RecordList rows={data.goals} label='goals' text={r => [r.title, r.kind]} group={r => r.completed ? 'Completed' : 'In progress'} amount={r => r.currentAmount}>{page => page.map(goal => <div className="ledger-row" key={goal.id}>
          <span><strong>{goal.title}</strong><small>{goal.kind === 'emergency_fund' ? 'Emergency fund · ' : ''}{goal.progressPercent}%{goal.completed ? ' · completed' : ''}</small></span>
          <strong>{money.format(goal.currentAmount)} / {money.format(goal.targetAmount)}</strong>
        </div>)}</RecordList>
      </section>}
    </>}
  </>;
}
