import { useAppContext } from '../context/dashboardContext';
import { useEffect, useState } from 'react';
import { Alert, Button, Chip, MenuItem, Tab, Tabs, TextField } from '@mui/material';
import { Add, Adjust, ArrowDownward, ArrowUpward, ChevronRight, Replay, Search, SwapHoriz, Undo, VisibilityOff } from '@mui/icons-material';
import { Link, useSearchParams } from 'react-router-dom';
import { apiService } from '../../services/api';
import { toMinorUnits } from './money';
import { money } from './ledger';
import { SAVINGS_MASK, useSavingsVisibility } from './useSavingsVisibility';
import LoadingIndicator from '../components/common/LoadingIndicator';
import EmptyState from '../components/common/EmptyState';

const types = {
  income: { label: 'Income', Icon: ArrowDownward, route: 'income', sign: '+' },
  expense: { label: 'Expense', Icon: ArrowUpward, route: 'expenses', sign: '−' },
  refund: { label: 'Refund', Icon: Replay, route: 'expenses', sign: '+' },
  transfer: { label: 'Transfer', Icon: SwapHoriz, sign: '' },
  adjustment: { label: 'Adjustment', Icon: Adjust, sign: '' },
  interest_paid: { label: 'Interest paid', Icon: ArrowUpward, sign: '−' },
  interest_received: { label: 'Interest received', Icon: ArrowDownward, sign: '+' },
};

export default function History() {
  const { revision, wallet, owner } = useAppContext();
  // AUDIT-R3: savings-linked rows masked until explicitly revealed
  // this visit (same per-visit rule as Accounts).
  const { showSavings, setShowSavings, savingsPinDialog, masked } = useSavingsVisibility();
  const [params, setParams] = useSearchParams();
  const key = params.toString();
  const activeFilterCount = ['q', 'type', 'accountId', 'label', 'method', 'tag', 'start', 'end', 'subcategory']
    .filter(field => params.get(field)?.trim()).length;
  const [result, setResult] = useState(null);
  const [activeView, setActiveView] = useState('transactions');
  const [filterError, setFilterError] = useState('');

  useEffect(() => {
    let active = true;
    apiService.get(`/history?${key}`).then(data => { if (active) setResult({ key, data }); })
      .catch(error => { if (active) setResult({ key, error: error.message }); });
    return () => { active = false; };
  }, [key, revision]);
  const data = result?.key === key ? result.data : null;
  const page = data?.page ?? 1;
  const error = result?.key === key ? result.error : null;

  const search = event => {
    event.preventDefault();
    const filters = new URLSearchParams(new FormData(event.currentTarget));
    if (filters.get('start') && filters.get('end') && filters.get('start') > filters.get('end')) {
      setFilterError('The to date must be on or after the from date.');
      return;
    }
    setFilterError('');
    for (const field of ['q', 'type', 'start', 'end', 'tag', 'accountId', 'method', 'label']) {
      if (!filters.get(field)?.trim()) filters.delete(field);
    }
    setParams(filters);
  };
  const changeHistoryPage = nextPage => {
    const next = new URLSearchParams(params);
    if (nextPage === 1) next.delete('page');
    else next.set('page', nextPage);
    setParams(next);
  };

  // Checkpoint 2.7: change-history feed with undo (compensating
  // entries; the audit trail itself is never rewritten).
  const [changes, setChanges] = useState(null);
  const [changeError, setChangeError] = useState('');
  const [undoBusy, setUndoBusy] = useState(0);
  const [changePage, setChangePage] = useState(1);
  const [changeKind, setChangeKind] = useState('');
  const hiddenKey = 'spendsmart-hidden-change-ids-' + owner;
  const [hiddenChanges, setHiddenChanges] = useState(() => {
    try { return new Set(JSON.parse(localStorage.getItem(hiddenKey) || '[]').map(Number)); }
    catch { return new Set(); }
  });
  useEffect(() => {
    let active = true;
    const kind = changeKind ? '&kind=' + encodeURIComponent(changeKind) : '';
    setChanges(null);
    setChangeError('');
    apiService.get('/entry-changes?page=' + changePage + kind)
      .then(feed => { if (active) setChanges(feed); })
      .catch(error => { if (active) setChangeError(error.message); });
    return () => { active = false; };
  }, [changePage, changeKind, revision]);
  const undoChange = async changeId => {
    setUndoBusy(changeId);
    setChangeError('');
    try {
      await apiService.post(`/entry-changes/${changeId}/undo`, {});
      setResult(null);
    } catch (undoError) {
      setChangeError(undoError.message);
    } finally {
      setUndoBusy(0);
    }
  };
  const describeChange = change => {
    const label = change.after?.category || change.after?.source
      || change.before?.category || change.before?.source || change.kind;
    const amount = change.after?.amount ?? change.before?.amount;
    const record = change.after || change.before || {};
    if (!showSavings && wallet?.accounts.some(a => a.kind === 'savings' &&
      [record.accountId, record.fromAccountId, record.toAccountId].includes(a.id))) return SAVINGS_MASK;
    return `${change.action}${change.undoesChangeId ? ` (undoes #${change.undoesChangeId})` : ''}: ${label}${amount ? ` ${money.format(amount)}` : ''}`;
  };

  const hideChange = changeId => {
    setHiddenChanges(previous => {
      const next = new Set(previous);
      next.add(changeId);
      try { localStorage.setItem(hiddenKey, JSON.stringify([...next])); } catch { /* best-effort */ }
      return next;
    });
  };

  return <>
    {savingsPinDialog}
    <header className="history-header">
      <div><span className="history-eyebrow">YOUR MONEY JOURNAL</span><h1>Transactions</h1><p>Every movement, all in one place.</p></div>
      <div className="history-header-actions">
        <Button component={Link} to="/dashboard/income?new=1" variant="outlined" startIcon={<Add />}>Income</Button>
        <Button component={Link} to="/dashboard/expenses?new=1" variant="contained" startIcon={<Add />}>Expense</Button>
      </div>
    </header>
    <Tabs className="history-view-tabs" value={activeView}
      onChange={(_event, value) => setActiveView(value)} aria-label="Transaction views" variant="scrollable" scrollButtons="auto">
      <Tab value="transactions" label="Transaction history" id="history-tab-transactions" aria-controls="history-panel-transactions" />
      <Tab value="changes" label="Recent changes" id="history-tab-changes" aria-controls="history-panel-changes" />
    </Tabs>
    <div role="tabpanel" id="history-panel-transactions" aria-labelledby="history-tab-transactions" hidden={activeView !== 'transactions'}>
    <section className="ledger-panel ledger-history-filters">
      <div className="history-filter-heading"><div><span className="history-eyebrow">FIND A RECORD</span><h2>Filter transactions</h2></div>
        <div className="history-filter-heading-actions">
          {activeFilterCount > 0
            ? <Chip size="small" color="primary" label={`${activeFilterCount} active filter${activeFilterCount === 1 ? '' : 's'}`} onDelete={() => { setFilterError(''); setParams({}); }} />
            : <Chip size="small" variant="outlined" label="All transactions" />}
          <Button size="small" onClick={() => setShowSavings(value => !value)}>{showSavings ? 'Hide savings' : 'Show savings balances'}</Button>
        </div>
      </div>
      <form key={key} className="history-filter-form" aria-label="Filter transactions" onSubmit={search}>
        <div className="history-filter-primary"><TextField label="Search transactions" name="q" size="small" defaultValue={params.get('q') || ''} inputProps={{ maxLength: 100 }} />
        <TextField select label="Type" name="type" size="small" defaultValue={params.get('type') || ''}>
          <MenuItem value="">All types</MenuItem>
          <MenuItem value="spending">Spending including refunds and interest</MenuItem>
          <MenuItem value="purchases">Expenses including refunds</MenuItem>
          <MenuItem value="earnings">Income including interest</MenuItem>
          {Object.entries(types).map(([value, { label }]) => <MenuItem key={value} value={value}>{label}</MenuItem>)}
        </TextField>
        <TextField select label="Account" name="accountId" size="small" defaultValue={params.get('accountId') || ''} sx={{ minWidth: 160 }}>
          <MenuItem value="">All accounts</MenuItem>
          {wallet?.accounts.map(a => <MenuItem key={a.id} value={String(a.id)}>{a.kind === 'savings' && !showSavings ? 'Savings (hidden)' : a.name}</MenuItem>)}
        </TextField>
        </div>
        <details className="history-advanced" open={['label', 'method', 'tag', 'subcategory'].some(field => params.has(field)) || undefined}>
          <summary>More filters</summary>
          <div className="history-filter-extra">
        {params.get('subcategory') && <input type="hidden" name="subcategory" value={params.get('subcategory')} />}
        <TextField name="label" label="Exact category or source" size="small" defaultValue={params.get('label') || ''} />
        <TextField name="method" label="Exact payment method" size="small" defaultValue={params.get('method') || ''} />
        <TextField label="From date" name="start" size="small" type="date" defaultValue={params.get('start') || ''} InputLabelProps={{ shrink: true }} error={Boolean(filterError)} />
        <TextField label="To date" name="end" size="small" type="date" defaultValue={params.get('end') || ''} InputLabelProps={{ shrink: true }} error={Boolean(filterError)} />
        {/* Phase 2.2: exact tag filter (income/expense rows only). */}
        <TextField label="Tag" name="tag" size="small" defaultValue={params.get('tag') || ''} inputProps={{ maxLength: 50 }} />
          </div>
        </details>
        <input type="hidden" name="size" value={params.get('size') || '25'} />
        {filterError && <p className="history-filter-error" role="alert">{filterError}</p>}
        <div className="history-filter-actions"><Button variant="contained" type="submit" startIcon={<Search />}>Apply filters</Button>
        {key && <Button onClick={() => { setFilterError(''); setParams({}); }}>Clear filters</Button>}</div>
      </form>
    </section>
    <section className="ledger-panel history-results" aria-label="Transaction results">
      <div className="history-section-heading"><div><span className="history-eyebrow">YOUR ACTIVITY</span><h2>Transaction history</h2></div>
        {data && <span className="history-count">{data.total} {data.total === 1 ? 'record' : 'records'}</span>}</div>
      {error && <Alert severity="error">{error}</Alert>}
      {!data && !error && <LoadingIndicator label="Loading transaction history" />}
      {data && <>
        {!data.items.length && <EmptyState message="No matching transactions." />}
        {data.items.map((row, index) => {
          const { label, Icon, route, sign } = types[row.type];
          const hide = masked(row);
          const accountText = hide
            ? (row.destination ? `${SAVINGS_MASK} → ${SAVINGS_MASK}` : SAVINGS_MASK)
            : (row.destination ? `${row.account} → ${row.destination}` : row.label);
          const content = <>
            <span className={`history-type-icon ${row.type}`}><Icon fontSize="small" /></span>
            <span className="history-row-main"><strong>{accountText}</strong>
              <small>{[row.subcategory, row.paymentMethod, !row.destination && !hide && row.account].filter(Boolean).join(' · ') || label}</small>
              {row.notes && !hide && <small className="history-row-note">{row.notes}</small>}
            </span>
            <span className="history-row-end"><strong className={`history-amount ${row.type}`}>{hide ? SAVINGS_MASK : `${sign}${money.format(row.type === 'refund' ? -toMinorUnits(row.amount) : row.amount)}`}</strong>
              <small>{label}</small></span>
            {route && <ChevronRight className="history-row-chevron" aria-hidden="true" fontSize="small" />}
          </>;
          const rowKey = `${row.type}-${row.id}`;
          return <div key={rowKey}>
            {(index === 0 || data.items[index - 1].date !== row.date) && <div className="history-date"><time dateTime={row.date}>{new Date(row.date + 'T12:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}</time></div>}
            {route
              ? <Link className="history-row" to={`/dashboard/${route}?entry=${row.id}`}>{content}</Link>
              : <div className="history-row">{content}</div>}
          </div>;
        })}
        <nav aria-label="History pages" className="record-pages">
          <span aria-live="polite">{data.total} matches</span>
          <select aria-label="Transactions per page" value={data.size} onChange={event => {
            const next = new URLSearchParams(params);
            next.set('size', event.target.value);
            next.delete('page');
            setParams(next);
          }}>
            {[5, 10, 25, 50].map(size => <option value={size} key={size}>{size} per page</option>)}
          </select>
          <Button disabled={page === 1} onClick={() => changeHistoryPage(page - 1)}>Previous</Button>
          <span>Page {page} of {Math.max(1, Math.ceil(data.total / data.size))}</span>
          <Button disabled={!data.hasMore} onClick={() => changeHistoryPage(page + 1)}>Next</Button>
        </nav>
      </>}
    </section>
    </div>
    <div role="tabpanel" id="history-panel-changes" aria-labelledby="history-tab-changes" hidden={activeView !== 'changes'}>
    <section className="ledger-panel history-changes" aria-label="Recent changes">
      <div className="history-section-heading"><div><span className="history-eyebrow">AUDIT TRAIL</span><h2>Recent changes</h2></div></div>
      <p>Review recorded changes and undo an eligible action. Hiding a change only removes it from this browser view.</p>
      <div className="ledger-controls" style={{ margin: '16px 0' }}>
        <TextField select size="small" label="Change type" value={changeKind} onChange={event => { setChangeKind(event.target.value); setChangePage(1); }}>
          <MenuItem value="">All changes</MenuItem>
          {['income', 'expense', 'adjustment', 'transfer', 'card_payment', 'loan_repayment', 'emi_payment'].map(kind => <MenuItem key={kind} value={kind}>{kind.replace('_', ' ')}</MenuItem>)}
        </TextField>
      </div>
      {changeError && <Alert severity="error">{changeError}</Alert>}
      {!changes && !changeError && <LoadingIndicator label="Loading changes…" />}
      {changes && <>
        {!changes.items.length && <EmptyState message="No changes recorded yet." />}
        {changes.items.filter(change => !hiddenChanges.has(change.id)).map(change => <div className="ledger-row" key={change.id}>
          <span className={`ledger-row-icon ${change.kind}`}><Undo fontSize="small" /></span>
          <span><strong>{describeChange(change)}</strong>
            <small>{change.createdAt ? new Date(change.createdAt).toLocaleString('en-IN') : ''} · {change.kind} #{change.entryId}</small></span>
          <div className="ledger-controls">
            {change.action !== 'undo' && <Button size="small" disabled={undoBusy === change.id}
              onClick={() => undoChange(change.id)}>{undoBusy === change.id ? 'Undoing…' : 'Undo'}</Button>}
            <Button size="small" startIcon={<VisibilityOff />} onClick={() => hideChange(change.id)}>Hide</Button>
          </div>
        </div>)}
        {(changePage > 1 || changes.hasMore) && <nav aria-label="Change pages" className="ledger-history-pages">
          <Button disabled={changePage === 1} onClick={() => setChangePage(page => page - 1)}>Previous</Button>
          <span>Page {changePage}</span>
          <Button disabled={!changes.hasMore} onClick={() => setChangePage(page => page + 1)}>Next</Button>
        </nav>}
      </>}
    </section>
    </div>
  </>;
}
