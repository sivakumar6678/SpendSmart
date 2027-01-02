import AccountSelect from '../../workspace/AccountSelect';
import PropTypes from 'prop-types';
import { useEffect, useState } from 'react';
import { 
  Dialog, 
  DialogTitle, 
  DialogContent, 
  DialogActions, 
  Button, 
  TextField, 
  FormControl, 
  InputLabel, 
  Select, 
  MenuItem, 
  Typography,
  Box
} from '@mui/material';
import { useAppContext } from '../../context/dashboardContext';
import { moneyValue } from '../../workspace/money';
import { expenseCategories, incomeSources, withCustomOptions } from '../../utils/categoryOptions';
import TagInput from '../../workspace/TagInput';
import { useTaxonomy } from '../../workspace/useTaxonomy';

const TransactionForm = ({ open, onClose, transaction = null, type = 'expense', onSaved = onClose }) => {
  const { updateTransaction, updateIncome } = useAppContext();
  const [formData, setFormData] = useState({
    category: transaction?.category || '',
    source: transaction?.source || '',
    amount: transaction?.amount || '',
    date: transaction?.date || new Date().toISOString().split('T')[0],
    payment_method: transaction?.paymentMethod || transaction?.payment_method || 'Cash',
    notes: transaction?.notes || '',
    accountId: transaction?.accountId ?? '',
    // Phase 2.2: taxonomy (only sent when the dialog was opened with them).
    subcategoryId: transaction?.subcategoryId ?? '',
    subcategory: transaction?.subcategory || '',
    tags: transaction?.tags || [],
  });
  // Phase 2.2: owned taxonomy for subcategory options + known tags.
  const { subcategoriesOf, tags: knownTags } = useTaxonomy(type);
  // Phase 5: exact-notes category suggestion (manual apply only).
  const [suggestion, setSuggestion] = useState(null);
  useEffect(() => {
    const notes = (formData.notes || '').trim();
    if (notes.length < 3) { setSuggestion(null); return undefined; }
    const timer = setTimeout(async () => {
      try {
        const { apiService } = await import('../../../services/api');
        const data = await apiService.get(`/suggestions/category?kind=${type}&notes=${encodeURIComponent(notes)}`);
        setSuggestion(data.suggestions?.[0] || null);
      } catch { setSuggestion(null); }
    }, 400);
    return () => clearTimeout(timer);
  }, [formData.notes, type]);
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
      if (type === 'expense' && !formData.category) {
        throw new Error('Please select a category');
      }
      
      if (type === 'income' && !formData.source) {
        throw new Error('Please select a source');
      }
      
      if (!formData.amount || isNaN(moneyValue(formData.amount)) || moneyValue(formData.amount) <= 0) {
        throw new Error('Please enter a valid amount');
      }
      
      if (!formData.date) {
        throw new Error('Please select a date');
      }
      
      if (!formData.payment_method) {
        throw new Error('Please select a payment method');
      }

      const transactionData = {
        ...formData,
        amount: String(formData.amount)
      };
      if (transaction?.cardId) transactionData.accountId = null;
      // Clear stale subcategory when the parent label changed.
      const parentLabel = type === 'expense' ? formData.category : formData.source;
      const validSubs = subcategoriesOf(parentLabel);
      if (formData.subcategoryId && !validSubs.some(s => s.id === Number(formData.subcategoryId))) {
        transactionData.subcategoryId = '';
        transactionData.subcategory = '';
      }
      // The shared API validator rejects an empty label even when that label
      // belongs to the other transaction type.
      if (type === 'income') delete transactionData.category;
      else delete transactionData.source;

      if (type === 'expense') {
        await updateTransaction(transaction.id, transactionData);
      } else {
        await updateIncome(transaction.id, transactionData);
      }

      onSaved();
    } catch (error) {
      setError(error.message);
    } finally {
      setLoading(false);
    }
  };

  const paymentMethods = [
    'Cash',
    'Credit Card',
    'Debit Card',
    'UPI',
    'Net Banking',
    'Bank Transfer',
    'Other'
  ];

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>
        {type === 'expense' ? 'Edit Expense' : 'Edit Income'}
      </DialogTitle>
      <DialogContent>
        <Box component="form" onSubmit={handleSubmit} sx={{ mt: 1 }}>
          {!transaction?.cardId && <AccountSelect value={formData.accountId} onChange={handleChange} />}
          {type === 'expense' ? (
            <FormControl fullWidth margin="normal">
              <InputLabel id="category-label">Category</InputLabel>
              <Select
                labelId="category-label"
                name="category"
                value={formData.category}
                onChange={handleChange}
                label="Category"
                required
              >
                {withCustomOptions(expenseCategories, formData.category).map(category => (
                  <MenuItem key={category} value={category}>{category}</MenuItem>
                ))}
              </Select>
            </FormControl>
          ) : (
            <FormControl fullWidth margin="normal">
              <InputLabel id="source-label">Source</InputLabel>
              <Select
                labelId="source-label"
                name="source"
                value={formData.source}
                onChange={handleChange}
                label="Source"
                required
              >
                {withCustomOptions(incomeSources, formData.source).map(source => (
                  <MenuItem key={source} value={source}>{source}</MenuItem>
                ))}
              </Select>
            </FormControl>
          )}

          {/* Phase 2.2: subcategory of the chosen parent (optional). */}
          <FormControl fullWidth margin="normal">
            <InputLabel id="subcategory-label">Subcategory (optional)</InputLabel>
            <Select
              labelId="subcategory-label"
              name="subcategoryId"
              value={formData.subcategoryId}
              onChange={event => {
                const selected = subcategoriesOf(type === 'expense' ? formData.category : formData.source)
                  .find(s => String(s.id) === String(event.target.value));
                setFormData(prev => ({
                  ...prev,
                  subcategoryId: event.target.value,
                  subcategory: selected?.name || '',
                }));
              }}
              label="Subcategory (optional)"
            >
              <MenuItem value="">None</MenuItem>
              {subcategoriesOf(type === 'expense' ? formData.category : formData.source).map(sub => (
                <MenuItem key={sub.id} value={sub.id}>{sub.name}</MenuItem>
              ))}
              {formData.subcategory && !subcategoriesOf(type === 'expense' ? formData.category : formData.source)
                .some(s => s.name === formData.subcategory) && (
                <MenuItem value={formData.subcategoryId || formData.subcategory}>{formData.subcategory}</MenuItem>
              )}
            </Select>
          </FormControl>

          <Box sx={{ mt: 2 }}>
            <TagInput
              value={formData.tags}
              allTags={knownTags}
              onChange={tags => setFormData(prev => ({ ...prev, tags }))}
            />
          </Box>

          <TextField
            margin="normal"
            required
            fullWidth
            label="Amount"
            name="amount"
            type="number"
            value={formData.amount}
            onChange={handleChange}
            InputProps={{ inputProps: { min: 0, step: 0.01 } }}
          />

          <TextField
            margin="normal"
            required
            fullWidth
            label="Date"
            name="date"
            type="date"
            value={formData.date}
            onChange={handleChange}
            InputLabelProps={{ shrink: true }}
          />

          <FormControl fullWidth margin="normal">
            <InputLabel id="payment-method-label">Payment Method</InputLabel>
            <Select
              disabled={Boolean(transaction?.cardId)} labelId="payment-method-label"
              name="payment_method"
              value={formData.payment_method}
              onChange={handleChange}
              label="Payment Method"
              required
            >
              {[...new Set([...paymentMethods, formData.payment_method].filter(Boolean))].map(method => (
                <MenuItem key={method} value={method}>{method}</MenuItem>
              ))}
            </Select>
          </FormControl>

          <TextField
            margin="normal"
            fullWidth
            label="Notes"
            name="notes"
            value={formData.notes}
            onChange={handleChange}
            multiline
            rows={2}
          />

          {/* Phase 5 suggestion: never auto-applied; user chooses. */}
          {suggestion && (
            <Box sx={{ mt: 1 }}>
              <Typography variant="caption" color="text.secondary">
                Suggested from your notes history ({suggestion.count}×):
              </Typography>{' '}
              <Button size="small" variant="outlined"
                onClick={() => setFormData(prev => type === 'expense'
                  ? { ...prev, category: suggestion.category, subcategoryId: suggestion.subcategoryId ?? '' }
                  : { ...prev, source: suggestion.category, subcategoryId: suggestion.subcategoryId ?? '' })}>
                {suggestion.category}{suggestion.subcategoryName ? ` / ${suggestion.subcategoryName}` : ''}
              </Button>
            </Box>
          )}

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
          {loading ? 'Saving...' : 'Update'}
        </Button>
      </DialogActions>
    </Dialog>
  );
};

TransactionForm.propTypes = {
  open: PropTypes.bool.isRequired,
  onClose: PropTypes.func.isRequired,
  onSaved: PropTypes.func,
  transaction: PropTypes.shape({ id: PropTypes.number, cardId: PropTypes.number, accountId: PropTypes.number, category: PropTypes.string, source: PropTypes.string, date: PropTypes.string, amount: PropTypes.oneOfType([PropTypes.number, PropTypes.string]), paymentMethod: PropTypes.string, payment_method: PropTypes.string, notes: PropTypes.string }),
  type: PropTypes.oneOf(['income', 'expense']),
};

export default TransactionForm;
