import { useCallback, useEffect, useState } from 'react';
import PropTypes from 'prop-types';
import {
  Alert, Button, FormControlLabel, MenuItem, Stack, Switch, Table, TableBody,
  TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { apiService } from '../../services/api';
import { money, localDate } from './ledger';
import EmptyState from '../components/common/EmptyState';
import LoadingIndicator from '../components/common/LoadingIndicator';

// Checkpoint 4.1: period-aware analytics aggregates (actuals only).
// Presets: daily/weekly/monthly/quarterly/yearly/salary (1st-anchored)/
// custom range. Savings figures stay hidden unless explicitly requested.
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

function BreakdownTable({ title, rows }) {
  const list = rows ?? [];
  return <section className="ledger-panel">
    <h2>{title}</h2>
    {!list.length && <EmptyState message="No data in this period." />}
    {!!list.length && <Table size="small">
      <TableHead><TableRow><TableCell>Label</TableCell><TableCell align="right">Amount</TableCell><TableCell align="right">Entries</TableCell></TableRow></TableHead>
      <TableBody>
        {list.map(row => <TableRow key={row.label}>
          <TableCell>{row.label}</TableCell>
          <TableCell align="right">{money.format(row.amount)}</TableCell>
          <TableCell align="right">{row.count}</TableCell>
        </TableRow>)}
      </TableBody>
    </Table>}
  </section>;
}

BreakdownTable.propTypes = {
  title: PropTypes.string,
  rows: PropTypes.arrayOf(PropTypes.shape(breakdownRowShape)),
};

export default function Analytics() {
  const today = new Date();
  const [preset, setPreset] = useState('monthly');
  const [month, setMonth] = useState(today.getMonth() + 1);
  const [year, setYear] = useState(today.getFullYear());
  const [anchor, setAnchor] = useState(localDate());
  const [startDate, setStartDate] = useState(localDate());
  const [endDate, setEndDate] = useState(localDate());
  const [includeSavings, setIncludeSavings] = useState(false);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const periodQuery = useCallback(() => {
    const base = new URLSearchParams({ preset, month: String(month), year: String(year), includeSavings: includeSavings ? '1' : '0' });
    if (preset === 'daily' || preset === 'weekly' || preset === 'salary') base.set('date', anchor);
    if (preset === 'custom') { base.set('start', startDate); base.set('end', endDate); }
    return base.toString();
  }, [preset, month, year, anchor, startDate, endDate, includeSavings]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await apiService.get(`/analytics?${periodQuery()}`));
      setError('');
    } catch (loadError) {
      setError(loadError.message);
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [periodQuery]);

  useEffect(() => { load(); }, [load]);

  return <>
    <header className="ledger-heading">
      <div><h1>Analytics</h1><p>Actual recorded income and spending for any period. Forecasts never appear here.</p></div>
    </header>
    <div className="ledger-controls" style={{ marginBottom: 16, flexWrap: 'wrap' }}>
      <TextField select size="small" label="Period" value={preset} onChange={e => setPreset(e.target.value)}>
        {PRESETS.map(([value, label]) => <MenuItem key={value} value={value}>{label}</MenuItem>)}
      </TextField>
      {(preset === 'daily' || preset === 'weekly' || preset === 'salary') && (
        <TextField size="small" type="date" label={preset === 'salary' ? 'Any date in cycle' : 'Date'} value={anchor}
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
      <Button variant="contained" onClick={load}>Refresh</Button>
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
          <p>{data.start} → {data.endExclusive} ({data.days} days{data.complete ? '' : ', incomplete'})</p></section>
        <section className="ledger-panel"><h2>Income</h2><strong>{money.format(data.totals.income)}</strong><p>Recorded in period</p></section>
        <section className="ledger-panel"><h2>Expenses</h2><strong>{money.format(data.totals.expenses)}</strong>
          <p>Essential {money.format(data.essentialTotal)} · Optional {money.format(data.optionalTotal)}</p></section>
        <section className="ledger-panel"><h2>Net worth</h2><strong>{money.format(data.netWorth.net)}</strong>
          <p>Assets {money.format(data.netWorth.assets)} − liabilities {money.format(data.netWorth.liabilities)}{data.netWorth.includesSavingsAccounts ? '' : ' (savings accounts excluded)'}</p></section>
      </div>

      <div className="ledger-columns">
        <BreakdownTable title="Expenses by category" rows={data.categories} />
        <BreakdownTable title="Income by source" rows={data.incomeSources} />
        <BreakdownTable title="Expenses by payment method" rows={data.paymentMethods} />
        <BreakdownTable title="Income by payment method" rows={data.incomeMethods} />
      </div>

      <section className="ledger-panel">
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
      </section>

      <div className="ledger-columns">
        <section className="ledger-panel">
          <h2>Wallets</h2>
          {!data.wallets.length && <EmptyState message="No accounts yet." />}
          {data.wallets.map(wallet => <div className="ledger-row" key={wallet.id}>
            <span><strong>{wallet.name}</strong><small>{wallet.kind}</small></span>
            <strong>{wallet.balance === null ? 'Hidden (savings)' : money.format(wallet.balance)}</strong>
          </div>)}
          {data.reservedBalance !== null && <Typography variant="body2" sx={{ mt: 1 }}>
            Reserved in pockets: {money.format(data.reservedBalance)}
          </Typography>}
        </section>
        <section className="ledger-panel">
          <h2>Debt</h2>
          <Typography variant="body2">
            Card outstanding {money.format(data.totalCardOutstanding)} of {money.format(data.totalCreditLimit)} limit ·
            Loan principal owed {money.format(data.debtPrincipal)} · Interest repaid {money.format(data.debtInterestRepaid)}
          </Typography>
          {data.creditCards.map(card => <div className="ledger-row" key={card.id}>
            <span><strong>{card.name}</strong><small>Available {money.format(card.availableCredit)}</small></span>
            <strong>{money.format(card.outstanding)}</strong>
          </div>)}
          {data.loans.map(loan => <div className="ledger-row" key={loan.id}>
            <span><strong>{loan.name}</strong><small>{loan.direction} · repaid principal {money.format(loan.repaidPrincipal)}</small></span>
            <strong>{money.format(loan.outstandingPrincipal)}</strong>
          </div>)}
        </section>
      </div>

      {data.goals !== null && <section className="ledger-panel">
        <h2>Saving goals</h2>
        <Typography variant="body2" sx={{ mb: 1 }}>Contributions approved in this period: {money.format(data.savingsContributions ?? 0)}</Typography>
        {!data.goals.length && <EmptyState message="No saving goals yet." />}
        {data.goals.map(goal => <div className="ledger-row" key={goal.id}>
          <span><strong>{goal.title}</strong><small>{goal.kind === 'emergency_fund' ? 'Emergency fund · ' : ''}{goal.progressPercent}%{goal.completed ? ' · completed' : ''}</small></span>
          <strong>{money.format(goal.currentAmount)} / {money.format(goal.targetAmount)}</strong>
        </div>)}
      </section>}
    </>}
  </>;
}
