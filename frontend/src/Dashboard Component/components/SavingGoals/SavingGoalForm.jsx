import PropTypes from 'prop-types';
import { useEffect, useState } from 'react';
import {
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Button,
  TextField,
  MenuItem,
  Typography,
  Box
} from '@mui/material';
import { apiService } from '../../../services/api';
import { useAppContext } from '../../context/dashboardContext';
import { moneyValue } from '../../workspace/money';


const SavingGoalForm = ({ open, onClose, goal = null }) => {
  const { addSavingGoal, updateSavingGoal } = useAppContext();
  const defaultDate = new Date(Date.now() + 30 * 24 * 60 * 60 * 1000).toISOString().split('T')[0];
  const [formData, setFormData] = useState({
    title: goal?.title || '',
    target_amount: goal?.target_amount || '',
    current_amount: goal?.current_amount || '0',
    target_date: goal?.target_date || defaultDate,
    priority: goal?.priority ?? 3,
    pocketId: goal?.pocket_id ?? '',
    accountId: goal?.account_id ?? '',
    kind: goal?.kind || 'goal'
  });
  const [pockets, setPockets] = useState([]);
  const [accounts, setAccounts] = useState([]);
  useEffect(() => {
    if (!open) return undefined;
    let active = true;
    apiService.get('/savings-pockets')
      .then(data => { if (active) setPockets(data.pockets || []); })
      .catch(() => { if (active) setPockets([]); });
    apiService.get('/accounts')
      .then(data => { if (active) setAccounts(data.accounts || []); })
      .catch(() => { if (active) setAccounts([]); });
    return () => { active = false; };
  }, [open]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const handleChange = (e) => {
    const { name, value } = e.target;
    setFormData(prev => ({ ...prev, [name]: value }));
  };



  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);

    try {
      // Validate form
      if (!formData.title.trim()) {
        throw new Error('Please enter a title for your goal');
      }

      if (!formData.target_amount || isNaN(moneyValue(formData.target_amount)) || moneyValue(formData.target_amount) <= 0) {
        throw new Error('Please enter a valid target amount');
      }

      if (moneyValue(formData.current_amount) < 0) {
        throw new Error('Current amount cannot be negative');
      }

      if (moneyValue(formData.current_amount) > moneyValue(formData.target_amount)) {
        throw new Error('Current amount cannot be greater than target amount');
      }

      if (!formData.target_date || new Date(formData.target_date) < new Date()) {
        throw new Error('Please select a future target date');
      }

      const goalData = {
        ...formData,
        target_amount: String(formData.target_amount),
        current_amount: String(formData.current_amount),
        target_date: formData.target_date, // Already in YYYY-MM-DD format
        priority: Number(formData.priority),
        pocketId: formData.pocketId ? Number(formData.pocketId) : null,
        accountId: formData.accountId ? Number(formData.accountId) : null,
        kind: formData.kind
      };
      if (goalData.pocketId && goalData.accountId) {
        throw new Error('Link either a pocket or an account, not both');
      }

      if (goal) {
        // Update existing goal
        await updateSavingGoal(goal.id, goalData);
      } else {
        // Create new goal
        await addSavingGoal(goalData);
      }

      onClose();
    } catch (error) {
      setError(error.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{goal ? 'Edit Saving Goal' : 'Create New Saving Goal'}</DialogTitle>
      <DialogContent>
        <Box component="form" onSubmit={handleSubmit} sx={{ mt: 1 }}>
          <TextField
            margin="normal"
            required
            fullWidth
            label="Goal Title"
            name="title"
            value={formData.title}
            onChange={handleChange}
            placeholder="e.g., New Laptop, Emergency Fund, Vacation"
          />

          <TextField
            margin="normal"
            required
            fullWidth
            label="Target Amount"
            name="target_amount"
            type="number"
            value={formData.target_amount}
            onChange={handleChange}
            InputProps={{ inputProps: { min: 0, step: 0.01 } }}
          />

          {goal && (
            <TextField
              margin="normal"
              fullWidth
              label="Current Amount"
              name="current_amount"
              type="number"
              value={formData.current_amount}
              onChange={handleChange}
              InputProps={{ inputProps: { min: 0, step: 0.01 } }}
              helperText="How much have you saved so far?"
            />
          )}

          <TextField
            margin="normal"
            required
            fullWidth
            label="Target Date"
            name="target_date"
            type="date"
            value={formData.target_date}
            onChange={handleChange}
            inputProps={{ min: new Date().toISOString().split('T')[0] }}
            InputLabelProps={{ shrink: true }}
          />

          <TextField
            margin="normal"
            select
            fullWidth
            label="Priority"
            name="priority"
            value={formData.priority}
            onChange={handleChange}
            helperText="1 is highest. Lists sort by priority, then deadline."
          >
            {[1, 2, 3, 4, 5].map(level => <MenuItem key={level} value={level}>{level}</MenuItem>)}
          </TextField>

          <TextField
            margin="normal"
            select
            fullWidth
            label="Goal type"
            name="kind"
            value={formData.kind}
            onChange={handleChange}
          >
            <MenuItem value="goal">Saving goal</MenuItem>
            <MenuItem value="emergency_fund">Emergency fund</MenuItem>
          </TextField>

          <TextField
            margin="normal"
            select
            fullWidth
            label="Linked pocket (optional)"
            name="pocketId"
            value={formData.pocketId}
            onChange={handleChange}
            helperText="Allocation contributions to this goal also reserve money in this pocket."
          >
            <MenuItem value="">None</MenuItem>
            {pockets.map(pocket => <MenuItem key={pocket.id} value={pocket.id}>{pocket.name}</MenuItem>)}
          </TextField>

          <TextField
            margin="normal"
            select
            fullWidth
            label="Linked account (optional)"
            name="accountId"
            value={formData.accountId}
            onChange={handleChange}
            helperText="Alternative to a pocket: contributions are checked against this account's balance."
          >
            <MenuItem value="">None</MenuItem>
            {accounts.map(account => <MenuItem key={account.id} value={account.id}>{account.name}</MenuItem>)}
          </TextField>

          {error && (
            <Typography color="error" variant="body2" sx={{ mt: 2 }}>
              {error}
            </Typography>
          )}
        </Box>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={loading}>Cancel</Button>
        <Button
          onClick={handleSubmit}
          variant="contained"
          color="primary"
          disabled={loading}
        >
          {loading ? 'Saving...' : (goal ? 'Update' : 'Create')}
        </Button>
      </DialogActions>
    </Dialog>
  );
};

SavingGoalForm.propTypes = {
  open: PropTypes.bool.isRequired,
  onClose: PropTypes.func.isRequired,
  goal: PropTypes.shape({ id: PropTypes.number, title: PropTypes.string, target_amount: PropTypes.oneOfType([PropTypes.number, PropTypes.string]), current_amount: PropTypes.oneOfType([PropTypes.number, PropTypes.string]), target_date: PropTypes.string, priority: PropTypes.number, pocket_id: PropTypes.number, kind: PropTypes.string }),
};

export default SavingGoalForm;