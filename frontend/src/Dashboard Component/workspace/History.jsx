import { useEffect, useState } from 'react';
import { Alert, Button, CircularProgress, MenuItem, TextField } from '@mui/material';
import { ArrowDownward, ArrowUpward, Search, SwapHoriz } from '@mui/icons-material';
import { Link, useSearchParams } from 'react-router-dom';
import { apiService } from '../../services/api';
import { money } from './ledger';

const types = {
  income: { label: 'Income', Icon: ArrowDownward, route: 'income', sign: '+' },
  expense: { label: 'Expense', Icon: ArrowUpward, route: 'expenses', sign: '−' },
  transfer: { label: 'Transfer', Icon: SwapHoriz, sign: '' },
};

export default function History() {
  const [params, setParams] = useSearchParams();
  const key = params.toString();
  const [result, setResult] = useState(null);
  const page = Math.max(1, Number(params.get('page')) || 1);
  useEffect(() => {
    let active = true;
    apiService.get(`/history?${key}`).then(data => { if (active) setResult({ key, data }); })
      .catch(error => { if (active) setResult({ key, error: error.message }); });
    return () => { active = false; };
  }, [key]);
  const data = result?.key === key ? result.data : null;
  const error = result?.key === key ? result.error : null;

  const search = event => {
    event.preventDefault();
    const filters = new URLSearchParams(new FormData(event.currentTarget));
    for (const field of ['q', 'type', 'start', 'end']) {
      if (!filters.get(field)?.trim()) filters.delete(field);
    }
    setParams(filters);
  };
  const changePage = nextPage => {
    const next = new URLSearchParams(params);
    if (nextPage === 1) next.delete('page');
    else next.set('page', nextPage);
    setParams(next);
  };

  return <>
    <header className="ledger-heading">
      <div><h1>Transaction history</h1><p>Find income, expenses and transfers in one place.</p></div>
    </header>
    <section className="ledger-panel ledger-history-filters">
      <form key={key} className="ledger-controls" aria-label="Filter transactions" onSubmit={search}>
        <TextField label="Search transactions" name="q" size="small" defaultValue={params.get('q') || ''} inputProps={{ maxLength: 100 }} />
        <TextField select label="Type" name="type" size="small" defaultValue={params.get('type') || ''}>
          <MenuItem value="">All types</MenuItem>
          {Object.entries(types).map(([value, { label }]) => <MenuItem key={value} value={value}>{label}</MenuItem>)}
        </TextField>
        <TextField label="From" name="start" size="small" type="date" defaultValue={params.get('start') || ''} InputLabelProps={{ shrink: true }} />
        <TextField label="To" name="end" size="small" type="date" defaultValue={params.get('end') || ''} InputLabelProps={{ shrink: true }} />
        <Button variant="contained" type="submit" startIcon={<Search />}>Search</Button>
        {key && <Button onClick={() => setParams({})}>Clear</Button>}
      </form>
    </section>
    <section className="ledger-panel" aria-label="Transaction results">
      {error && <Alert severity="error">{error}</Alert>}
      {!data && !error && <CircularProgress size={24} aria-label="Loading transaction history" />}
      {data && <>
        {!data.items.length && <p>No matching transactions.</p>}
        {data.items.map(row => {
          const { label, Icon, route, sign } = types[row.type];
          const content = <>
            <span className={`ledger-row-icon ${row.type}`}><Icon fontSize="small" /></span>
            <span><strong>{row.destination ? `${row.account} → ${row.destination}` : row.label}</strong>
              <small>{[row.date, label, row.paymentMethod, !row.destination && row.account].filter(Boolean).join(' · ')}</small>
              {row.notes && <small>{row.notes}</small>}
            </span>
            <strong>{sign}{money.format(row.amount)}</strong>
          </>;
          const rowKey = `${row.type}-${row.id}`;
          return route
            ? <Link className="ledger-row" key={rowKey} to={`/dashboard/${route}?entry=${row.id}`}>{content}</Link>
            : <div className="ledger-row" key={rowKey}>{content}</div>;
        })}
        {(page > 1 || data.hasMore) && <nav aria-label="History pages" className="ledger-history-pages">
          <Button disabled={page === 1} onClick={() => changePage(page - 1)}>Previous</Button>
          <span>Page {page}</span>
          <Button disabled={!data.hasMore} onClick={() => changePage(page + 1)}>Next</Button>
        </nav>}
      </>}
    </section>
  </>;
}
