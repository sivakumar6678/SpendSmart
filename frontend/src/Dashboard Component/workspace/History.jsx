import { useAppContext } from '../context/dashboardContext';
import { useEffect, useState } from 'react';
import { Alert, Button, MenuItem, TextField } from '@mui/material';
import { Adjust, ArrowDownward, ArrowUpward, Replay, Search, SwapHoriz, Undo, VisibilityOff } from '@mui/icons-material';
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
  const { showSavings, setShowSavings, masked } = useSavingsVisibility();
  const [params, setParams] = useSearchParams();
  const key = params.toString();
  const [result, setResult] = useState(null);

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
    <header className="ledger-heading">
      <div><h1>Transaction history</h1><p>Find income, expenses and transfers in one place.</p></div>
      <div className="ledger-controls">
        <Button size="small" onClick={() => setShowSavings(value => !value)}>
          {showSavings ? 'Hide savings' : 'Show savings balances'}
        </Button>
      </div>
    </header>
    <section className="ledger-panel ledger-history-filters">
      <form key={key} className="ledger-controls" aria-label="Filter transactions" onSubmit={search}>
        <TextField label="Search transactions" name="q" size="small" defaultValue={params.get('q') || ''} inputProps={{ maxLength: 100 }} />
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
        {params.get('subcategory') && <input type="hidden" name="subcategory" value={params.get('subcategory')} />}
        <TextField name="label" label="Exact category or source" size="small" defaultValue={params.get('label') || ''} />
        <TextField name="method" label="Exact payment method" size="small" defaultValue={params.get('method') || ''} />
        <input type="hidden" name="size" value={params.get('size') || '25'} />
        <TextField label="From" name="start" size="small" type="date" defaultValue={params.get('start') || ''} InputLabelProps={{ shrink: true }} />
        <TextField label="To" name="end" size="small" type="date" defaultValue={params.get('end') || ''} InputLabelProps={{ shrink: true }} />
        {/* Phase 2.2: exact tag filter (income/expense rows only). */}
        <TextField label="Tag" name="tag" size="small" defaultValue={params.get('tag') || ''} inputProps={{ maxLength: 50 }} />
        <Button variant="contained" type="submit" startIcon={<Search />}>Search</Button>
        {key && <Button onClick={() => setParams({})}>Clear</Button>}
      </form>
    </section>
    <section className="ledger-panel" aria-label="Transaction results">
      {error && <Alert severity="error">{error}</Alert>}
      {!data && !error && <LoadingIndicator label="Loading transaction history" />}
      {data && <>
        {!data.items.length && <EmptyState message="No matching transactions." />}
        {data.items.map(row => {
          const { label, Icon, route, sign } = types[row.type];
          const hide = masked(row);
          const accountText = hide
            ? (row.destination ? `${SAVINGS_MASK} → ${SAVINGS_MASK}` : SAVINGS_MASK)
            : (row.destination ? `${row.account} → ${row.destination}` : row.label);
          const content = <>
            <span className={`ledger-row-icon ${row.type}`}><Icon fontSize="small" /></span>
            <span><strong>{accountText}</strong>
              <small>{[row.date, label, row.subcategory, row.paymentMethod, !row.destination && !hide && row.account].filter(Boolean).join(' · ')}</small>
              {row.notes && !hide && <small>{row.notes}</small>}
            </span>
            <strong>{hide ? SAVINGS_MASK : `${sign}${money.format(row.type === 'refund' ? -toMinorUnits(row.amount) : row.amount)}`}</strong>
          </>;
          const rowKey = `${row.type}-${row.id}`;
          return route
            ? <Link className="ledger-row" key={rowKey} to={`/dashboard/${route}?entry=${row.id}`}>{content}</Link>
            : <div className="ledger-row" key={rowKey}>{content}</div>;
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
    <section className="ledger-panel" aria-label="Recent changes">
      <h2>Recent changes</h2>
      <p>Every create, edit and delete is recorded here. Undo applies a compensating change; history is never rewritten. Hide only removes a row from this browser view.</p>
      <div className="ledger-controls" style={{ marginBottom: 12 }}>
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
  </>;
}
