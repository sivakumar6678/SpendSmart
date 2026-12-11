import { useEffect, useState } from 'react';
import PropTypes from 'prop-types';
import { useSearchParams } from 'react-router-dom';
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle } from '@mui/material';
import { apiService } from '../../services/api';
import TransactionForm from '../components/Transactions/TransactionForm';
import { money } from './ledger';

export default function EntryDetails({ type, onChange }) {
  const [params, setParams] = useSearchParams();
  const id = params.get('entry');
  const [result, setResult] = useState(null);
  const editing = params.get('edit') === '1';
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const resource = type === 'income' ? 'incomes' : 'transactions';
  const endpoint = `/${resource}/${id}`;

  useEffect(() => {
    if (!id) return;
    let active = true;
    apiService.get(endpoint).then(entry => { if (active) setResult({ id, entry }); })
      .catch(error => { if (active) setResult({ id, error: error.message }); });
    return () => { active = false; };
  }, [endpoint, id]);

  const close = () => {
    setConfirming(false);
    setResult(null);
    const next = new URLSearchParams(params);
    next.delete('entry');
    next.delete('edit');
    setParams(next, { replace: true });
  };
  const remove = async () => {
    setDeleting(true);
    try {
      await apiService.delete(endpoint);
      close();
      await onChange();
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
  if (editing && entry) return <TransactionForm transaction={entry} type={type} open
    onClose={() => edit(false)} onSaved={() => { close(); onChange(); }} />;

  return <Dialog open onClose={() => !deleting && close()} fullWidth maxWidth="xs">
    <DialogTitle>{confirming ? 'Delete transaction?' : type === 'income' ? 'Income details' : 'Expense details'}</DialogTitle>
    <DialogContent>
      {result?.id === id && result.error && <Alert severity="error">{result.error}</Alert>}
      {entry ? <dl className="ledger-details">
        <dt>{type === 'income' ? 'Source' : 'Category'}</dt><dd>{entry.source || entry.category}</dd>
        <dt>Amount</dt><dd>{money.format(entry.amount)}</dd>
        <dt>Date</dt><dd>{entry.date}</dd>
        <dt>Payment method</dt><dd>{entry.paymentMethod}</dd>
        {entry.notes && <><dt>Notes</dt><dd>{entry.notes}</dd></>}
      </dl> : result?.id !== id && <p role="status">Loading transaction…</p>}
    </DialogContent>
    <DialogActions>
      <Button onClick={close} disabled={deleting}>Close</Button>
      {entry && (confirming ? <Button color="error" disabled={deleting} onClick={remove}>Confirm delete</Button> : <>
        <Button color="error" onClick={() => setConfirming(true)}>Delete</Button>
        <Button variant="contained" onClick={() => edit(true)}>Edit</Button>
      </>)}
    </DialogActions>
  </Dialog>;
}
EntryDetails.propTypes = { type: PropTypes.oneOf(['income', 'expense']).isRequired, onChange: PropTypes.func.isRequired };
