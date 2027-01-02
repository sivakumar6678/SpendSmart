import { useAppContext } from '../../context/dashboardContext';
import PropTypes from 'prop-types';
import { useState } from 'react';
import {
  Alert,
  Box,
  Typography,
  Paper,
  Grid,
  TextField,
  Button,
  Chip,
  FormControl,
  InputLabel,
  Select,
  MenuItem,
  Collapse,
} from '@mui/material';
import {
  FilterList as FilterIcon,
  Clear as ClearIcon,
  Search as SearchIcon
} from '@mui/icons-material';

import { expenseCategories, incomeSources } from '../../utils/categoryOptions';

const AdvancedFilters = ({ type = 'expense', onApply, onClear, topLevel, subcategoriesOf }) => {

  const { wallet } = useAppContext();
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [filters, setFilters] = useState({
    q: '', accountId: '', start_date: '',
    end_date: '',
    min_amount: '',
    max_amount: '',
    category: '',
    source: '',
    tag: '', subcategory: '', payment_method: ''
  });

  const [errorMessage, setErrorMessage] = useState('');

  const handleChange = (e) => {
    const { name, value } = e.target;
    setFilters(prev => ({ ...prev, [name]: value, subcategory: ['category', 'source'].includes(name) ? '' : name === 'subcategory' ? value : prev.subcategory }));
  };

  const handleApplyFilters = () => {
    if (filters.start_date && filters.end_date && filters.start_date > filters.end_date) {
      setErrorMessage('Start date must be on or before end date.');
      return;
    }
    setErrorMessage('');
    onApply(Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== '')));
  };
  const children = subcategoriesOf(filters.source || filters.category);
  const labels = topLevel.length ? topLevel.map(item => item.name)
    : type === 'expense' ? expenseCategories : incomeSources;

  const paymentMethods = [
    'Cash',
    'Credit Card',
    'Debit Card',
    'UPI',
    'Net Banking',
    'Bank Transfer',
    'Other'
  ];
  const activeCount = Object.entries(filters).filter(([, value]) => value !== '').length;

  return (
    <Paper className="advanced-filter-panel" sx={{ p: 2, mb: 3 }}>
      <Box className="advanced-filter-heading">
        <div>
          <Typography variant="h6" component="h3">
            <FilterIcon sx={{ mr: 1, verticalAlign: 'middle' }} />
            Filter transactions
          </Typography>
          <Typography variant="body2" color="text.secondary">
            Narrow results by account, date, amount, category or source.
          </Typography>
        </div>
        <div className="advanced-filter-status">
          {activeCount > 0
            ? <Chip size="small" color="primary" label={`${activeCount} active`} onDelete={() => { setFilters({ q: '', accountId: '', start_date: '', end_date: '', min_amount: '', max_amount: '', category: '', source: '', tag: '', subcategory: '', payment_method: '' }); onClear(); }} />
            : <Chip size="small" variant="outlined" label="All records" />}
          <Button variant={filtersOpen ? 'outlined' : 'contained'} size="small"
            onClick={() => setFiltersOpen(!filtersOpen)}>
            {filtersOpen ? 'Hide filters' : 'Show filters'}
          </Button>
        </div>
      </Box>
      
      <Collapse in={filtersOpen}>
        <Box sx={{ mt: 2 }}>
          {errorMessage && <Alert severity="error" sx={{ mb: 2 }}>{errorMessage}</Alert>}
          <Grid container spacing={2}>
            <Grid item xs={12} sm={6}>
              <TextField fullWidth name="q" label="Search" placeholder="Label, notes or payment method" value={filters.q}
                onChange={handleChange} inputProps={{ maxLength: 100 }} helperText="Matches words in labels and notes." />
            </Grid>
            <Grid item xs={12} sm={6}>
              <TextField fullWidth select name="accountId" label="Account" value={filters.accountId} onChange={handleChange}>
                <MenuItem value="">All accounts</MenuItem>
                {wallet?.accounts.map(a => <MenuItem key={a.id} value={a.id}>{a.name}</MenuItem>)}
              </TextField>
            </Grid>
            <Grid item xs={12} sm={6}>
              <TextField
                fullWidth
                label="From date"
                name="start_date"
                type="date"
                value={filters.start_date}
                onChange={handleChange}
                InputLabelProps={{ shrink: true }}
              />
            </Grid>
            <Grid item xs={12} sm={6}>
              <TextField
                fullWidth
                label="To date"
                name="end_date"
                type="date"
                value={filters.end_date}
                onChange={handleChange}
                InputLabelProps={{ shrink: true }}
              />
            </Grid>
            <Grid item xs={12} sm={6}>
              <TextField
                fullWidth
                label="Minimum amount"
                name="min_amount"
                type="number"
                value={filters.min_amount}
                onChange={handleChange}
                InputProps={{ inputProps: { min: 0, step: 0.01 } }}
              />
            </Grid>
            <Grid item xs={12} sm={6}>
              <TextField
                fullWidth
                label="Maximum amount"
                name="max_amount"
                type="number"
                value={filters.max_amount}
                onChange={handleChange}
                InputProps={{ inputProps: { min: 0, step: 0.01 } }}
              />
            </Grid>
            <Grid item xs={12} sm={6}>
              <FormControl fullWidth>
                <InputLabel id="payment-method-label">Payment Method</InputLabel>
                <Select
                  labelId="payment-method-label"
                  name="payment_method"
                  value={filters.payment_method}
                  onChange={handleChange}
                  label="Payment Method"
                >
                  <MenuItem value="">All</MenuItem>
                  {paymentMethods.map(method => (
                    <MenuItem key={method} value={method}>{method}</MenuItem>
                  ))}
                </Select>
              </FormControl>
            </Grid>
            <Grid item xs={12} sm={6}>
              {type === 'expense' ? (
                <FormControl fullWidth>
                  <InputLabel id="category-label">Category</InputLabel>
                  <Select
                    labelId="category-label"
                    name="category"
                    value={filters.category}
                    onChange={handleChange}
                    label="Category"
                  >
                    <MenuItem value="">All</MenuItem>
                    {labels.map(category => (
                      <MenuItem key={category} value={category}>{category}</MenuItem>
                    ))}
                  </Select>
                </FormControl>
              ) : (
                <FormControl fullWidth>
                  <InputLabel id="source-label">Source</InputLabel>
                  <Select
                    labelId="source-label"
                    name="source"
                    value={filters.source}
                    onChange={handleChange}
                    label="Source"
                  >
                    <MenuItem value="">All</MenuItem>
                    {labels.map(source => (
                      <MenuItem key={source} value={source}>{source}</MenuItem>
                    ))}
                  </Select>
                </FormControl>
              )}
            </Grid>
            <Grid item xs={12} sm={6}>
              <TextField fullWidth name="tag" label="Tag" value={filters.tag} onChange={handleChange} />
            </Grid>
            <Grid item xs={12} sm={6}>
              <TextField fullWidth select name="subcategory" label="Subcategory" disabled={!children.length}
                value={filters.subcategory} onChange={handleChange}>
                <MenuItem value="">All</MenuItem>
                {children.map(item => <MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}
              </TextField>
            </Grid>
          </Grid>

          <Box sx={{ display: 'flex', justifyContent: 'flex-end', flexWrap: 'wrap', mt: 2, gap: 1 }}>
            <Button
              variant="outlined"
              startIcon={<ClearIcon />}
              onClick={onClear}
            >
              Clear
            </Button>
            <Button
              variant="contained"
              color="primary"
              startIcon={<SearchIcon />}
              onClick={handleApplyFilters}
            >
              Apply Filters
            </Button>
          </Box>
        </Box>
      </Collapse>
    </Paper>
  );
};

AdvancedFilters.propTypes = {
  topLevel: PropTypes.array.isRequired,
  subcategoriesOf: PropTypes.func.isRequired,
  onApply: PropTypes.func.isRequired,
  onClear: PropTypes.func.isRequired,
  type: PropTypes.oneOf(['income', 'expense']),
};

export default AdvancedFilters;