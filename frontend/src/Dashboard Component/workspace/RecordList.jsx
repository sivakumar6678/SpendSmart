import PropTypes from 'prop-types';
import { useState } from 'react';
import { Button, MenuItem, TextField } from '@mui/material';
import { recordPage } from './recordPage';

const defaults = { query: '', selected: '', from: '', to: '', order: '', page: 1, size: 10 };

export default function RecordList({ label, rows = [], text, group, date, amount, children }) {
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
  return <>
    <div className="record-tools" role="group" aria-label={label + ' filters'}>
      <TextField {...input('query')} type="search" label={'Search ' + label} />
      <TextField {...input('order')} select label="Sort">
        <MenuItem value="">Default order</MenuItem>
        <MenuItem value="name">A to Z</MenuItem>
        {date && <MenuItem value="earliest">Earliest first</MenuItem>}
        {date && <MenuItem value="latest">Latest first</MenuItem>}
        {amount && <MenuItem value="highest">Highest amount</MenuItem>}
        {amount && <MenuItem value="lowest">Lowest amount</MenuItem>}
      </TextField>
      {group && <TextField {...input('selected')} select label="Filter">
        <MenuItem value="">All</MenuItem>
        {filters.selected && !groups.includes(filters.selected) && <MenuItem value={filters.selected}>{filters.selected}</MenuItem>}
        {groups.map(value => <MenuItem key={value} value={value}>{value}</MenuItem>)}
      </TextField>}
      {date && ['from', 'to'].map(name => <TextField key={name} {...input(name)} label={name === 'from' ? 'From' : 'To'}
        type="date" InputLabelProps={{ shrink: true }} error={Boolean(invalid)} />)}
      <Button size="small" onClick={() => setFilters({ ...defaults, size: filters.size })}>Reset</Button>
    </div>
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
  group: PropTypes.func, date: PropTypes.func, amount: PropTypes.func, children: PropTypes.func.isRequired,
};
