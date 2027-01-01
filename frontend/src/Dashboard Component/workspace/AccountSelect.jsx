import { useAppContext } from '../context/dashboardContext';
import PropTypes from 'prop-types';
import { Link } from 'react-router-dom';
import { MenuItem, TextField } from '@mui/material';

export default function AccountSelect({ value, onChange }) {
  const { wallet, loading } = useAppContext();
  const accounts = wallet?.accounts ?? [];
  const error = !wallet && !loading ? 'Could not load accounts.' : '';
  return <TextField select fullWidth label="Bank / account" name="accountId" value={value ?? ''} onChange={onChange}
    disabled={Boolean(error)} helperText={error || <Link to="/dashboard/accounts">Manage banks & accounts (optional)</Link>}>
    <MenuItem value="">Unassigned</MenuItem>
    {value && !accounts.some(account => account.id === value) && <MenuItem value={value}>Linked account</MenuItem>}
    {accounts.map(account => <MenuItem key={account.id} value={account.id}>{account.name} · {account.kind}</MenuItem>)}
  </TextField>;
}
AccountSelect.propTypes = { value: PropTypes.oneOfType([PropTypes.number, PropTypes.string]), onChange: PropTypes.func.isRequired };
