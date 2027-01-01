import RecordList from './RecordList';
import { useAppContext } from '../context/dashboardContext';
import { useEffect, useState } from 'react';
import PropTypes from 'prop-types';
import { useSearchParams } from 'react-router-dom';
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, TextField } from '@mui/material';
import { apiService } from '../../services/api';
import TransactionForm from '../components/Transactions/TransactionForm';
import { money } from './ledger';
import LoadingIndicator from '../components/common/LoadingIndicator';

export default function EntryDetails({ type }) {
  const { revision } = useAppContext();
  const [params, setParams] = useSearchParams();
  const id = params.get('entry');
  const [result, setResult] = useState(null);
  const editing = params.get('edit') === '1';
  const [confirming, setConfirming] = useState(() => params.get('confirmDelete') === '1');
  const [deleting, setDeleting] = useState(false);
  const [refunding, setRefunding] = useState(false);
  const [refundBusy, setRefundBusy] = useState(false);
  const [history, setHistory] = useState(null);
  const resource = type === 'income' ? 'incomes' : 'transactions';
  const endpoint = `/${resource}/${id}`;

  useEffect(() => {
    setConfirming(params.get('confirmDelete') === '1');
  }, [params]);

  useEffect(() => {
    if (!id) return;
    let active = true;
    apiService.get(endpoint).then(entry => { if (active) setResult({ id, entry }); })
      .catch(error => { if (active) setResult({ id, error: error.message }); });
    // Checkpoint 2.7: per-entry change history (advisory; silent on failure).
    apiService.collection(`/entries/${type === 'income' ? 'income' : 'expense'}/${id}/changes`, 'items')
      .then(feed => { if (active) setHistory(feed.items); })
      .catch(() => { if (active) setHistory([]); });
    return () => { active = false; };
  }, [endpoint, id, type, revision]);

  const close = () => {
    setConfirming(false);
    setRefunding(false);
    setResult(null);
    const next = new URLSearchParams(params);
    next.delete('entry');
    next.delete('edit');
    next.delete('confirmDelete');
    setParams(next, { replace: true });
  };
  const remove = async () => {
    setDeleting(true);
    try {
      await apiService.delete(endpoint);
      close();
    } catch (error) {
      setResult(old => ({ ...old, error: error.message }));
    } finally {
      setDeleting(false);
    }
  };
  if (!id) return null;
  const entry = result?.id === id ? result.entry : null;
  const edit = active => {
    const next = new URLSearchParams(params);
    if (active) next.set('edit', '1');
    else next.delete('edit');
    setParams(next, { replace: !active });
  };
  const refund = async event => {
    event.preventDefault();
    setRefundBusy(true);
    try {
      const amount = new FormData(event.currentTarget).get('refundAmount');
      await apiService.post(`/transactions/${entry.id}/refund`, { amount: String(amount) });
      close();
    } catch (error) {
      setResult(old => ({ ...old, error: error.message }));
    } finally {
      setRefundBusy(false);
    }
  };
  if (editing && entry) return <TransactionForm transaction={entry} type={type} open
    onClose={() => edit(false)} onSaved={close} />;

  const isRefund = Boolean(entry?.refundOf);
  const canRefund = type === 'expense' && entry && !isRefund;

  return <Dialog open onClose={() => !deleting && !refundBusy && close()} fullWidth maxWidth="xs">
    <DialogTitle>{confirming ? 'Delete transaction?' : refunding ? 'Record refund' : type === 'income' ? 'Income details' : isRefund ? 'Refund details' : 'Expense details'}</DialogTitle>
    <DialogContent>
      {result?.id === id && result.error && <Alert severity="error">{result.error}</Alert>}
      {entry && refunding ? <form onSubmit={refund} id="refund-form">
        <p>Refund part or all of this {money.format(entry.amount)} {entry.category} expense. It reduces spending; it is not new income.</p>
        <TextField required autoFocus fullWidth type="number" name="refundAmount" label="Refund amount"
          inputProps={{ min: '0.01', step: '0.01', max: String(entry.amount) }} defaultValue={String(entry.amount)} />
      </form> : entry ? <dl className="ledger-details">
        <dt>{type === 'income' ? 'Source' : 'Category'}</dt><dd>{entry.source || entry.category}</dd>
        <dt>Amount</dt><dd>{isRefund ? `−${money.format(entry.amount)}` : money.format(entry.amount)}</dd>
        <dt>Date</dt><dd>{entry.date}</dd>
        <dt>Payment method</dt><dd>{entry.paymentMethod}</dd>
        {isRefund && <><dt>Type</dt><dd>Refund of expense #{entry.refundOf}</dd></>}
        {entry.notes && <><dt>Notes</dt><dd>{entry.notes}</dd></>}
        {history?.length > 1 && <>
          <dt>History</dt><dd>
            <RecordList label="changes" rows={history} text={r => [r.action, r.createdAt]} group={r => r.action} date={r => r.createdAt}>
              {page => page.map(change => <p key={change.id}>{change.createdAt?.slice(0, 10)} · {change.action} · {money.format(change.after?.amount ?? change.before?.amount ?? entry.amount)}</p>)}
            </RecordList>
          </dd>
        </>}
      </dl> : result?.id !== id && <LoadingIndicator label="Loading transaction…" />}
    </DialogContent>
    <DialogActions>
      <Button onClick={close} disabled={deleting || refundBusy}>Close</Button>
      {entry && refunding ? <Button type="submit" form="refund-form" variant="contained" disabled={refundBusy}>Record refund</Button>
        : entry && (confirming ? <Button color="error" disabled={deleting} onClick={remove}>Confirm delete</Button> : <>
          {canRefund && <Button onClick={() => setRefunding(true)}>Refund</Button>}
          <Button color="error" onClick={() => setConfirming(true)}>Delete</Button>
          {!isRefund && <Button variant="contained" onClick={() => edit(true)}>Edit</Button>}
        </>)}
    </DialogActions>
  </Dialog>;
}
EntryDetails.propTypes = { type: PropTypes.oneOf(['income', 'expense']).isRequired };
