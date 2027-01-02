import PropTypes from 'prop-types';
import { useState } from 'react';
import { Button, Chip, MenuItem, TextField } from '@mui/material';
import { FilterListOutlined, RestartAltOutlined, SearchOutlined } from '@mui/icons-material';
import { recordPage } from './recordPage';

const defaults = { query: '', selected: '', from: '', to: '', order: '', page: 1, size: 10 };

export default function RecordList({ label, rows = [], text, group, date, amount, filterLabel = 'Group', compact = false, children }) {
  const [expanded, setExpanded] = useState(false);
  const [filters, setFilters] = useState(defaults);
  const update = patch => setFilters(old => ({ ...old, page: 1, ...patch }));
  const input = name => ({
    size: 'small', value: filters[name],
    onChange: event => update({ [name]: event.target.value }),
  });
  const groups = group ? [...new Set(rows.map(group).filter(Boolean))].sort() : [];
  const { items, current, count, start, pages } = recordPage(rows, { text, date, amount, group }, filters);
  const invalid = filters.from && filters.to && filters.from > filters.to;
  if (!rows.length) return null;
  const activeCount = [filters.query, filters.selected, filters.from, filters.to, filters.order].filter(Boolean).length;
  return <>
    <section className="record-filter" aria-label={label + ' filters'}>
      {!compact && <div className="record-filter-heading">
        <div>
          <span className="record-filter-kicker"><FilterListOutlined fontSize="inherit" /> FIND AND SORT</span>
          <strong>{count} matching {count === 1 ? 'record' : 'records'}</strong>
        </div>
        {activeCount > 0
          ? <Chip size="small" color="primary" label={`${activeCount} active`} onDelete={() => setFilters({ ...defaults, size: filters.size })} />
          : <Chip size="small" variant="outlined" label="All records" />}
      </div>}
      <div className="record-tools" role="group" aria-label={label + ' controls'}>
        <TextField
          {...input('query')}
          type="search"
          label={'Search ' + label}
          placeholder={compact ? undefined : 'Type a name or detail'}
          InputProps={{ startAdornment: <SearchOutlined fontSize="small" color="action" /> }}
        />
        {compact && <Button variant="outlined" startIcon={<FilterListOutlined />} aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}>Filters{activeCount > 0 && ' (' + activeCount + ')'}</Button>}
        {(!compact || expanded) && <>
        {group && <TextField {...input('selected')} select label={filterLabel}>
          <MenuItem value="">All {filterLabel.toLowerCase()}s</MenuItem>
          {filters.selected && !groups.includes(filters.selected) && <MenuItem value={filters.selected}>{filters.selected}</MenuItem>}
          {groups.map(value => <MenuItem key={value} value={value}>{value}</MenuItem>)}
        </TextField>}
        <TextField {...input('order')} select label="Sort by">
          <MenuItem value="">Default order</MenuItem>
          <MenuItem value="name">Name: A to Z</MenuItem>
          {date && <MenuItem value="earliest">Date: earliest first</MenuItem>}
          {date && <MenuItem value="latest">Date: latest first</MenuItem>}
          {amount && <MenuItem value="highest">Amount: highest first</MenuItem>}
          {amount && <MenuItem value="lowest">Amount: lowest first</MenuItem>}
        </TextField>
        {date && <details className="record-date-filter" open={Boolean(filters.from || filters.to)}>
          <summary>Date range</summary>
          <div>
            {['from', 'to'].map(name => <TextField key={name} {...input(name)} label={name === 'from' ? 'From date' : 'To date'}
              type="date" InputLabelProps={{ shrink: true }} error={Boolean(invalid)} />)}
          </div>
        </details>}
        </>}
        {(!compact || activeCount > 0) && <Button className="record-reset"  size="small" startIcon={<RestartAltOutlined />} disabled={!activeCount}
          onClick={() => setFilters({ ...defaults, size: filters.size })}>Reset</Button>}
      </div>
      {invalid && <p className="record-filter-error" role="alert">The to date must be on or after the from date.</p>}
    </section>
    {count ? children(items) : <p role="status">{invalid ? 'Choose an end date on or after the start.' : 'No matching records. Try changing the filters.'}</p>}
    <nav className="record-pages" aria-label={label + ' pages'}>
      <span aria-live="polite">{count ? start + 1 : 0}–{start + items.length} of {count}</span>
      <select aria-label={label + ' per page'} value={filters.size} onChange={event => update({ size: Number(event.target.value) })}>
        {[5, 10, 25, 50].map(n => <option key={n} value={n}>{n} per page</option>)}
      </select>
      {pages > 1 && <>
        <Button size="small" disabled={current === 1} onClick={() => update({ page: current - 1 })}>Previous</Button>
        <span>{current} / {pages}</span>
        <Button size="small" disabled={current === pages} onClick={() => update({ page: current + 1 })}>Next</Button>
      </>}
    </nav>
  </>;
}

RecordList.propTypes = {
  label: PropTypes.string.isRequired, rows: PropTypes.array, text: PropTypes.func.isRequired,
  group: PropTypes.func, date: PropTypes.func, amount: PropTypes.func, filterLabel: PropTypes.string, compact: PropTypes.bool,
  children: PropTypes.func.isRequired,
};
