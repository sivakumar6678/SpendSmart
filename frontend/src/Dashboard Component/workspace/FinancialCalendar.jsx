import PropTypes from 'prop-types';
import { Link } from 'react-router-dom';
import { Alert, Button, IconButton, TextField } from '@mui/material';
import { ChevronLeft, ChevronRight, Add } from '@mui/icons-material';
import { localDate, money } from './ledger';
import { differenceMoney } from './money';
import RecordList from './RecordList';
import LoadingIndicator from '../components/common/LoadingIndicator';

const kinds = {
  income: ['Income due', 'schedules'], expense: ['Expense due', 'schedules'],
  loan: ['Loan EMI', 'accounts?view=loans'],
  goal: ['Goal deadline', 'goals'], planned: ['Planned expense', 'planned'],
  card_due: ['Card / Pay Later bill', 'accounts?view=cards'],
};
const fullDate = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'long', year: 'numeric' });
const monthName = new Intl.DateTimeFormat('en-IN', { month: 'long', year: 'numeric' });

export default function FinancialCalendar({ period, selected, onSelect, onMonth, onAdd, calendar, error, retry, renderPlan }) {
  const [year, month] = period.split('-').map(Number);
  const first = new Date(year, month - 1, 1);
  const days = new Date(year, month, 0).getDate();
  const today = localDate();
  const shift = delta => onMonth(localDate(new Date(year, month - 1 + delta, 1)).slice(0, 7));
  const events = (selected ? calendar?.byDay[selected] : calendar?.events) ?? [];
  const dateLabel = selected ? fullDate.format(new Date(selected + 'T12:00:00')) : monthName.format(first);

  return <>
    <section className="ledger-panel planning-calendar">
      <div className="planning-toolbar">
        <div className="planning-nav">
          <IconButton aria-label="Previous month" disabled={period === '1900-01'} onClick={() => shift(-1)}><ChevronLeft /></IconButton>
          <h2 aria-live="polite">{monthName.format(first)}</h2>
          <IconButton aria-label="Next month" disabled={period === '9997-12'} onClick={() => shift(1)}><ChevronRight /></IconButton>
        </div>
        <div className="ledger-controls">
          <Button onClick={() => onSelect(today)}>Today</Button>
          <TextField type="month" label="Jump to month" size="small" key={period}
            defaultValue={period} InputLabelProps={{ shrink: true }}
            inputProps={{ min: '1900-01', max: '9997-12' }}
            onChange={event => {
              const value = event.target.value;
              if (/^\d{4}-(0[1-9]|1[0-2])$/.test(value) && value >= '1900-01' && value <= '9997-12') onMonth(value);
            }} />
        </div>
      </div>
      {error ? <Alert severity="error" action={<Button onClick={retry}>Retry</Button>}>{error}</Alert> :
        !calendar ? <LoadingIndicator label="Loading calendar" /> : <>
          <dl className="planning-totals" aria-label="Expected amounts for the whole month">
            <div><dt>Expected in</dt><dd>{money.format(calendar.expectedIn)}</dd></div>
            <div><dt>Expected out</dt><dd>{money.format(calendar.expectedOut)}</dd></div>
            <div><dt>Expected net</dt><dd>{money.format(differenceMoney(calendar.expectedIn, calendar.expectedOut))}</dd></div>
          </dl>
          <p>Plans, schedules and derived card/Pay Later bills appear together. Card bills remain settlements in Accounts, not duplicate expenses.</p>
          {calendar.truncated && <Alert severity="warning">Some occurrences are missing from this month.</Alert>}
          <div className="planning-grid" role="group" aria-label="Financial calendar">
            {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map(day => <span key={day}>{day}</span>)}
            {Array.from({ length: days }, (_, i) => {
              const date = new Date(year, month - 1, i + 1);
              const iso = localDate(date);
              const dayEvents = calendar.byDay[iso] ?? [];
              return <button key={iso} type="button" aria-pressed={selected === iso}
                aria-current={iso === today ? 'date' : undefined}
                aria-label={fullDate.format(date) + ', ' + dayEvents.length + ' events'}
                style={!i ? { gridColumnStart: (first.getDay() + 6) % 7 + 1 } : undefined}
                onClick={() => onSelect(selected === iso ? '' : iso)}>
                <span>{i + 1}</span>
                {!!dayEvents.length && <span className="planning-markers">
                  {Array.from(new Set(dayEvents.map(event => event.direction || 'reminder'))).map(kind =>
                    <i key={kind} className={kind} />)}
                  <small>{dayEvents.length}</small>
                </span>}
              </button>;
            })}
          </div>
          <div className="planning-legend">
            <span><i className="in" />Incoming</span><span><i className="out" />Outgoing</span>
            <span><i />Reminder</span>
          </div>
        </>}
    </section>
    {calendar && <section className="ledger-panel planning-agenda">
      <div className="planning-toolbar">
        <h2>{dateLabel} · {events.length} {events.length === 1 ? 'event' : 'events'}</h2>
        {selected && <div className="ledger-controls">
          <Button onClick={() => onSelect('')}>Show whole month</Button>
          <Button variant="outlined" startIcon={<Add />} onClick={() => onAdd(selected)}>Plan for this day</Button>
        </div>}
      </div>
      {!events.length && <p>{selected ? 'Nothing due on this day.' : 'Nothing due this month.'}</p>}
      <RecordList key={selected || period} rows={events} label="events" text={event => [event.title, kinds[event.kind][0]]}
        date={event => event.date} group={event => kinds[event.kind][0]} filterLabel="Event type" amount={event => event.amount}>
        {page => page.map(event => {
          const [label, route] = kinds[event.kind];
          const key = [event.kind, event.refId, event.date].join('-');
          if (event.kind === 'planned') {
            // Calendar details still work when the separate plans request fails.
            return renderPlan(event.refId) ?? <div className="planning-row" key={key}>
              <span><strong>{event.title}</strong><small>{event.date} · {label}</small></span>
              <strong>{money.format(event.amount)}</strong>
            </div>;
          }
          return <Link className="planning-row" key={key} to={'/dashboard/' + route}>
            <span><strong>{event.title}</strong>
              <small>{event.date} · {label}{event.direction && (event.direction === 'in' ? ' · Incoming' : ' · Outgoing')}</small>
            </span>
            <strong>{event.amount == null ? 'Review' : money.format(event.amount)}</strong>
            <ChevronRight fontSize="small" />
          </Link>;
        })}
      </RecordList>
    </section>}
  </>;
}

FinancialCalendar.propTypes = {
  period: PropTypes.string.isRequired, selected: PropTypes.string.isRequired,
  onSelect: PropTypes.func.isRequired, onMonth: PropTypes.func.isRequired,
  onAdd: PropTypes.func.isRequired, calendar: PropTypes.object, error: PropTypes.string,
  retry: PropTypes.func.isRequired, renderPlan: PropTypes.func.isRequired,
};
