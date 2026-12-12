import { useEffect, useState } from 'react';
import PropTypes from 'prop-types';
import { Alert, Button, MenuItem, TextField } from '@mui/material';
import { ArrowDownward, ArrowUpward, DownloadOutlined, East, PaymentsOutlined, WalletOutlined } from '@mui/icons-material';
import { Link, useSearchParams } from 'react-router-dom';
import { apiService } from '../../services/api';
import { localDate, money } from './ledger';
import { moneyValue, toMinorUnits } from './money';
import { SAVINGS_MASK, useSavingsVisibility } from './useSavingsVisibility';
import CategoryCharts from './CategoryCharts';
import NoteDeck from '../../NoteDeck';
import LoadingIndicator from '../components/common/LoadingIndicator';
import EmptyState from '../components/common/EmptyState';

function Breakdown({ title, items, total }) {
  return <section className="ledger-panel">
    <h2>{title}</h2>
    {items.length === 0 && <p className="ledger-muted">No spending in this period.</p>}
    {items.map(({ label, amount }) => <div className="ledger-breakdown" key={label}>
      <div><span>{label}</span><strong>{money.format(amount)}</strong></div>
      <div className="ledger-track"><div style={{ width: `${moneyValue(total) > 0 ? Math.min(100, moneyValue(amount) / moneyValue(total) * 100) : 0}%` }} /></div>
    </div>)}
  </section>;
}
Breakdown.propTypes = { title: PropTypes.string.isRequired, items: PropTypes.array.isRequired, total: PropTypes.oneOfType([PropTypes.number, PropTypes.string]).isRequired };

export default function Overview({ view = 'overview' }) {
  // AUDIT-R3: savings-linked recent rows masked until revealed this visit.
  const { showSavings, setShowSavings, masked } = useSavingsVisibility();
  const report = view === 'report';
  const showOverview = view === 'overview';
  const showCategories = view === 'categories';
  const today = new Date();
  const [params, setParams] = useSearchParams();
  const selectedMonth = Number(params.get('month'));
  const selectedYear = Number(params.get('year'));
  const month = Number.isInteger(selectedMonth) && selectedMonth >= 1 && selectedMonth <= 12 ? selectedMonth : today.getMonth() + 1;
  const year = Number.isInteger(selectedYear) && selectedYear >= 1900 && selectedYear <= 9998 ? selectedYear : today.getFullYear();
  const period = `month=${month}&year=${year}`;
  const [result, setResult] = useState(null);
  const [wallet, setWallet] = useState(null);
  useEffect(() => {
    let active = true;
    apiService.get(`/overview?${period}`).then(data => { if (active) setResult({ period, data }); })
      .catch(error => { if (active) setResult({ period, error: error.message }); });
    return () => { active = false; };
  }, [period]);
  useEffect(() => {
    if (!showOverview) return;
    let active = true;
    apiService.get('/accounts').then(data => { if (active) setWallet(data); })
      .catch(error => { if (active) setWallet({ error: error.message }); });
    return () => { active = false; };
  }, [showOverview]);
  const data = result?.period === period ? result.data : null;
  const error = result?.period === period ? result.error : null;
  const monthLabel = new Intl.DateTimeFormat('en', { month: 'long', year: 'numeric' });
  const updatePeriod = (key, value) => setParams({ month: String(month), year: String(year), [key]: value }, { replace: true });

  const download = () => {
    const escape = value => {
      const text = String(value);
      return '"' + (/^[=+@\-\t\r]/.test(text) && typeof value === 'string' ? "'" : '') + text.replaceAll('"', '""') + '"';
    };
    const rows = [
      ['Period', monthLabel.format(new Date(year, month - 1, 1))],
      ['Opening balance', data.openingBalance], ['Income received', data.income],
      ['Total income', data.totalIncome], ['Expenses', data.expenses], ['Net balance', data.netBalance],
      // AUDIT-R3: the summary CSV carries period totals only (no
      // account-linked rows); note savings are included in totals.
      ['Note', 'Totals include savings-account activity'],
      [], ['Income source', 'Amount'], ...data.incomeSources.map(row => [row.label, row.amount]),
      [], ['Expense category', 'Amount'], ...data.categories.map(row => [row.label, row.amount]),
      [], ['Payment method', 'Amount'], ...data.paymentMethods.map(row => [row.label, row.amount]),
    ];
    const url = URL.createObjectURL(new Blob([rows.map(row => row.map(escape).join(',')).join('\r\n')], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `SpendSmart-${year}-${String(month).padStart(2, '0')}-summary.csv`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  return <>
    {showOverview && <section className="ledger-journal-intro" aria-labelledby="journal-title">
      <div><span className="ledger-journal-kicker">YOUR PERSONAL MONEY JOURNAL</span><h2 id="journal-title">Small spends. <em>Big picture.</em></h2><p>A place for every rupee, and a clearer view of your month.</p>
        <div className="ledger-controls"><Button component={Link} to="/dashboard/income?new=1" variant="contained">Add income</Button><Button component={Link} to="/dashboard/expenses?new=1" variant="outlined">Add expense</Button></div>
      </div><NoteDeck />
    </section>}
    <header className="ledger-heading">
      <div><h1>{report ? 'Monthly reports' : showCategories ? 'Categories' : 'Overview'}</h1><p>{report ? 'Review and export your monthly totals.' : showCategories ? 'Income and spending for the selected month.' : 'See where your money came from and where it went.'}</p></div>
      <div className="ledger-controls">
        <TextField select size="small" label="Month" value={month} onChange={event => updatePeriod('month', event.target.value)}>
          {Array.from({ length: 12 }, (_, index) => <MenuItem key={index} value={index + 1}>
            {new Intl.DateTimeFormat('en', { month: 'long' }).format(new Date(2020, index, 1))}
          </MenuItem>)}
        </TextField>
        <TextField key={year} type="number" size="small" label="Year" defaultValue={year} inputProps={{ min: 1900, max: 9998 }}
          onBlur={event => {
            if (event.target.value && event.target.validity.valid) updatePeriod('year', event.target.value);
            else event.target.value = year;
          }}
          onKeyDown={event => { if (event.key === 'Enter') event.target.blur(); }} />
        {report && <Button variant="contained" startIcon={<DownloadOutlined />} disabled={!data} onClick={download}>Export CSV</Button>}
      </div>
    </header>
    {error && <Alert severity="error">{error}</Alert>}
    {!data && !error && <LoadingIndicator label="Loading monthly totals" />}
    {data && <>
      {!showCategories && <div className="ledger-metrics">
        <section className="ledger-panel ledger-balance"><WalletOutlined /><h2>Net balance</h2><strong>{money.format(data.netBalance)}</strong><p>{monthLabel.format(new Date(year, month - 1, 1))}</p></section>
        <section className="ledger-panel"><ArrowUpward color="success" /><h2>Total income</h2><strong>{money.format(data.totalIncome)}</strong><p>{money.format(data.openingBalance)} opening + {money.format(data.income)} received</p></section>
        <section className="ledger-panel"><ArrowDownward color="error" /><h2>Expenses</h2><strong>{money.format(data.expenses)}</strong><p>Spent in the selected month</p></section>
        {!report && <Link to="/dashboard/accounts" className="ledger-panel ledger-account-link"><PaymentsOutlined color="primary" /><h2>Available balance</h2>
          <strong>{wallet?.accounts?.length ? money.format(wallet.availableBalance) : '—'}</strong>
          <p>{wallet?.error || (wallet?.accounts?.length ? 'Cash, banks and wallets' : 'View or add accounts')} <East fontSize="inherit" /></p>
        </Link>}
      </div>}
      <CategoryCharts incomeSources={data.incomeSources} categories={data.categories} />
      {!showCategories && <div className="ledger-columns">
        <Breakdown title="Spending by payment method" items={data.paymentMethods} total={data.expenses} />
      </div>}
      {showOverview && <section className="ledger-panel">
        <h2>Recent activity</h2>
        {data.recent.length === 0 && <EmptyState message="No transactions in this period." />}
        {data.recent.map(row => {
          const minor = toMinorUnits(row.amount);
          const hide = masked(row);
          return <Link className="ledger-row" to={`/dashboard/${row.type === 'income' ? 'income' : 'expenses'}?entry=${row.id}`} key={`${row.type}-${row.id}`}>
            <span className={`ledger-row-icon ${row.type}`}>{row.type === 'income' ? <ArrowUpward /> : <ArrowDownward />}</span>
            <span><strong>{hide ? SAVINGS_MASK : `${row.label}${row.type === 'refund' ? ' (refund)' : ''}`}</strong><small>{row.date === localDate() ? 'Today' : row.date} · {row.paymentMethod}</small></span>
            <strong>{hide ? SAVINGS_MASK : `${row.type === 'income' ? '+' : row.type === 'refund' ? '+' : '−'}${money.format(minor < 0n ? -minor : minor)}`}</strong>
            <East fontSize="small" />
          </Link>;
        })}
        <p className="ledger-muted"><Button size="small" onClick={() => setShowSavings(value => !value)}>{showSavings ? 'Hide savings' : 'Show savings balances'}</Button></p>
      </section>}
    </>}
  </>;
}
Overview.propTypes = { view: PropTypes.oneOf(['overview', 'report', 'categories']) };
