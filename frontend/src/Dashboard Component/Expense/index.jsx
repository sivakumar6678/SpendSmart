import PropTypes from 'prop-types';
import EntryDetails from '../workspace/EntryDetails';
import AccountSelect from '../workspace/AccountSelect';
import { useSearchParams } from 'react-router-dom';
import AdvancedFilters from '../components/Transactions/AdvancedFilters';
import { apiService } from '../../services/api.js';
import { formatMoney } from '../workspace/money';
import { expenseCategories, withCustomOptions } from '../utils/categoryOptions';
import TagInput from '../workspace/TagInput';
import { useTaxonomy } from '../workspace/useTaxonomy';
import { isOnline, newIdempotencyKey, queueCreate } from '../../offlineQueue';
import { useState, useEffect } from "react";
import {
    TextField,
    Button,
    MenuItem,
    Typography,
    Box,
    Card,
    CardContent,
    Grid,
    Table,
    TableBody,
    TableCell,
    TableContainer,
    TableHead,
    TableRow,
    Snackbar,
    Alert,
    InputAdornment,
    Chip,
    Collapse
} from '@mui/material';
import {
    Add as AddIcon,
    Clear as ClearIcon,
    MoneyOff as ExpenseIcon,
    Edit as EditIcon,
    Delete as DeleteIcon
} from '@mui/icons-material';

const ExpenseForm = ({ onSuccess }) => {
    const [params, setParams] = useSearchParams();
    const showForm = params.get('new') === '1';
    const setShowForm = (visible) => {
        const next = new URLSearchParams(params);
        if (visible) next.set('new', '1');
        else next.delete('new');
        setParams(next, { replace: true });
    };
    const viewEntry = (id) => {
        const next = new URLSearchParams(params);
        next.set('entry', id);
        setParams(next);
    };

    const { subcategoriesOf, tags: knownTags } = useTaxonomy('expense');
    const [expense, setExpense] = useState({
        category: "",
        amount: "",
        date: "",
        paymentMethod: "Cash",
        notes: "",
        subcategoryId: "",
        tags: [],
    });

    const [loading, setLoading] = useState(false);
    const [message, setMessage] = useState("");
    const [severity, setSeverity] = useState("success");
    const [originalExpenses, setOriginalExpenses] = useState([]);
    const [recentExpenses, setRecentExpenses] = useState([]);
    const [totalMonthlyExpense, setTotalMonthlyExpense] = useState(0);
    const [totalAllTimeExpense, setTotalAllTimeExpense] = useState(0);
    const [expensePage, setExpensePage] = useState(1);
    const expensePageSize = 10;
    const [expensePagination, setExpensePagination] = useState({ total: 0, hasMore: false });
    const [expenseFiltered, setExpenseFiltered] = useState(false);
    const [filters, setFilters] = useState({
        month: "",
        category: "",
        paymentMethod: "",
    });

    const handleChange = (e) => {
        const { name, value } = e.target;
        setExpense({ ...expense, [name]: value });
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        setLoading(true);
        try {
            const payload = { ...expense, idempotencyKey: newIdempotencyKey() };
            if (!isOnline()) {
                // Phase 6: queue offline; SyncStatus replays with the key.
                await queueCreate('expense', payload);
                window.dispatchEvent(new Event('spendsmart:queued'));
                setMessage("Saved offline — it will sync when you reconnect.");
                setSeverity("success");
                setExpense({ category: "", amount: "", date: "", paymentMethod: "Cash", notes: "", subcategoryId: "", tags: [] });
                setShowForm(false);
                return;
            }
            await apiService.expense.add(payload);
            setMessage("Expense added successfully!");
            setSeverity("success");
            setExpense({ category: "", amount: "", date: "", paymentMethod: "Cash", notes: "", subcategoryId: "", tags: [] });
            setShowForm(false);
            fetchUserExpenses();
            if (onSuccess) onSuccess();
        } catch (error) {
            setMessage(error.message || "Failed to add expense.");
            setSeverity("error");
        } finally {
            setLoading(false);
        }
    };

    const fetchUserExpenses = async (page = expensePage) => {
        try {
            const data = await apiService.expense.getAll({ limit: expensePageSize, offset: (page - 1) * expensePageSize });
            setOriginalExpenses(data.recentExpenses);
            setRecentExpenses(data.recentExpenses);
            setExpensePagination({
                total: data.pagination?.total ?? data.recentExpenses.length,
                hasMore: data.pagination?.hasMore ?? false,
            });
            setTotalMonthlyExpense(data.totalMonthlyExpenses ?? 0);
            setTotalAllTimeExpense(data.totalExpenses ?? 0);
        } catch (error) {
            console.error(error);
        }
    };

    useEffect(() => {
        if (!expenseFiltered) fetchUserExpenses(expensePage);
    }, [expensePage, expenseFiltered]);

    const handleFilterChange = (e, type) => {
        const value = e.target.value;
        const newFilters = { ...filters, [type]: value };
        setFilters(newFilters);

        let filtered = [...originalExpenses];
        if (newFilters.month) {
            filtered = filtered.filter(item => new Date(item.date).getMonth() + 1 === parseInt(newFilters.month));
        }
        if (newFilters.category) {
            filtered = filtered.filter(item => item.category === newFilters.category);
        }
        if (newFilters.paymentMethod) {
            filtered = filtered.filter(item => item.paymentMethod === newFilters.paymentMethod);
        }
        setExpenseFiltered(true);
        setRecentExpenses(filtered);
        setExpensePage(1);
    };

    const clearFilters = () => {
        setFilters({ month: "", category: "", paymentMethod: "" });
        setExpenseFiltered(false);
        setExpensePage(1);
        fetchUserExpenses(1);
    };

    return (
        <Box>
            <Grid container spacing={3}>
                <Grid item xs={12} sm={6}>
                    <Card sx={{ bgcolor: 'error.main', color: 'error.contrastText' }}>
                        <CardContent sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                            <Box>
                                <Typography variant="h6">Total Expenses (All Time)</Typography>
                                <Typography variant="h3" fontWeight="bold">
                                    {formatMoney(totalAllTimeExpense)}
                                </Typography>
                            </Box>
                            <ExpenseIcon sx={{ fontSize: 60, opacity: 0.8 }} />
                        </CardContent>
                    </Card>
                </Grid>
                <Grid item xs={12} sm={6}>
                    <Card sx={{ bgcolor: 'error.light', color: 'error.contrastText' }}>
                        <CardContent sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                            <Box>
                                <Typography variant="h6">This Month&apos;s Expenses</Typography>
                                <Typography variant="h3" fontWeight="bold">
                                    {formatMoney(totalMonthlyExpense)}
                                </Typography>
                            </Box>
                            <ExpenseIcon sx={{ fontSize: 60, opacity: 0.8 }} />
                        </CardContent>
                    </Card>
                </Grid>

                <Grid item xs={12}>
                    <Card>
                        <CardContent>
                            <Box display="flex" justifyContent="space-between" alignItems="center" mb={2}>
                                <Typography variant="h6">Expense Transactions</Typography>
                                <Button
                                    variant="contained"
                                    startIcon={showForm ? <ClearIcon /> : <AddIcon />}
                                    onClick={() => setShowForm(!showForm)}
                                    color={showForm ? "secondary" : "primary"}
                                >
                                    {showForm ? 'Cancel' : 'Add New Expense'}
                                </Button>
                            </Box>

                            <Collapse in={showForm}>
                                <Box component="form" onSubmit={handleSubmit} sx={{ mb: 4, p: 2, bgcolor: 'background.default', borderRadius: 2 }}>
                                    <Grid container spacing={2}>
                                        <Grid item xs={12} md={6}>
                                            <TextField select fullWidth label="Category" name="category" value={expense.category} onChange={e => { handleChange(e); setExpense(prev => ({ ...prev, subcategoryId: "" })); }} required>
                                                {withCustomOptions(expenseCategories, expense.category).map(opt => (
                                                    <MenuItem key={opt} value={opt}>{opt}</MenuItem>
                                                ))}
                                            </TextField>
                                        </Grid>
                                        <Grid item xs={12} md={6}>
                                            <TextField select fullWidth label="Subcategory (optional)" name="subcategoryId" value={expense.subcategoryId} onChange={handleChange}>
                                                <MenuItem value="">None</MenuItem>
                                                {subcategoriesOf(expense.category).map(sub => (
                                                    <MenuItem key={sub.id} value={sub.id}>{sub.name}</MenuItem>
                                                ))}
                                            </TextField>
                                        </Grid>
                                        <Grid item xs={12}>
                                            <TagInput value={expense.tags} allTags={knownTags}
                                                onChange={tags => setExpense(prev => ({ ...prev, tags }))} label="Tags (optional)" />
                                        </Grid>
                                        <Grid item xs={12} md={6}>
                                            <TextField fullWidth label="Amount" name="amount" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={expense.amount} onChange={handleChange} required InputProps={{ startAdornment: <InputAdornment position="start">₹</InputAdornment> }} />
                                        </Grid>
                                        <Grid item xs={12} md={6}>
                                            <TextField fullWidth label="Date" name="date" type="date" value={expense.date} onChange={handleChange} required InputLabelProps={{ shrink: true }} />
                                        </Grid>
                                        <Grid item xs={12} md={6}>
                                            <TextField select fullWidth label="Payment Method" name="paymentMethod" value={expense.paymentMethod} onChange={handleChange}>
                                                {["Cash", "Card", "UPI", "Bank Transfer"].map(opt => <MenuItem key={opt} value={opt}>{opt}</MenuItem>)}
                                            </TextField>
                                        </Grid>
                                        <Grid item xs={12} sm={6}>
                                            <AccountSelect value={expense.accountId} onChange={handleChange} />
                                        </Grid>
                                        <Grid item xs={12}>
                                            <TextField fullWidth label="Notes" name="notes" value={expense.notes} onChange={handleChange} multiline rows={2} />
                                        </Grid>
                                        <Grid item xs={12}>
                                            <Button type="submit" variant="contained" fullWidth size="large" disabled={loading}>
                                                {loading ? 'Adding...' : 'Save Expense'}
                                            </Button>
                                        </Grid>
                                    </Grid>
                                </Box>
                            </Collapse>

                            <Box sx={{ display: 'flex', gap: 2, mb: 3, flexWrap: 'wrap' }}>
                                <TextField select size="small" label="Month" value={filters.month} onChange={(e) => handleFilterChange(e, 'month')} sx={{ minWidth: 150 }}>
                                    <MenuItem value="">All Months</MenuItem>
                                    {Array.from({ length: 12 }, (_, i) => (
                                        <MenuItem key={i + 1} value={i + 1}>{new Date(0, i).toLocaleString('en-US', { month: 'long' })}</MenuItem>
                                    ))}
                                </TextField>
                                <Button variant="outlined" startIcon={<ClearIcon />} onClick={clearFilters}>Clear Filters</Button>
                            </Box>

                            <AdvancedFilters type="expense" onFilterResults={results => { setExpenseFiltered(true); setRecentExpenses(results); setExpensePage(1); }} onClear={() => { setExpenseFiltered(false); setExpensePage(1); fetchUserExpenses(1); }} />
                            <EntryDetails type="expense" onChange={async () => { await fetchUserExpenses(); await onSuccess?.(); }} />
                            <TableContainer>
                                <Table>
                                    <TableHead>
                                        <TableRow>
                                            <TableCell>Date</TableCell>
                                            <TableCell>Category</TableCell>
                                            <TableCell>Method</TableCell>
                                            <TableCell>Notes</TableCell>
                                            <TableCell align="right">Amount</TableCell>
                                            <TableCell>Actions</TableCell>
                                        </TableRow>
                                    </TableHead>
                                    <TableBody>
                                        {recentExpenses.slice(expenseFiltered ? (expensePage - 1) * expensePageSize : 0, expenseFiltered ? expensePage * expensePageSize : recentExpenses.length).map((row) => (
                                            <TableRow key={row.id} hover onClick={() => viewEntry(row.id)} sx={{ cursor: 'pointer' }}>
                                                <TableCell>{new Date(`${row.date}T00:00:00`).toLocaleDateString()}</TableCell>
                                                <TableCell><Chip label={row.category} color="primary" variant="outlined" size="small" /></TableCell>
                                                <TableCell>{row.paymentMethod}</TableCell>
                                                <TableCell sx={{ color: 'text.secondary', maxWidth: 200 }} noWrap>{row.notes}</TableCell>
                                                <TableCell align="right" sx={{ fontWeight: 'bold', color: 'error.main' }}>
                                                    {formatMoney(row.amount)}
                                                </TableCell>
                                                <TableCell>
                                                    <Button size="small" onClick={event => { event.stopPropagation(); viewEntry(row.id); }}>Details</Button>
                                                    <Button size="small" startIcon={<EditIcon />} onClick={event => { event.stopPropagation(); const next = new URLSearchParams(params); next.set('entry', row.id); next.set('edit', '1'); setParams(next); }}>Edit</Button>
                                                    <Button size="small" color="error" startIcon={<DeleteIcon />} onClick={event => { event.stopPropagation(); const next = new URLSearchParams(params); next.set('entry', row.id); next.set('confirmDelete', '1'); setParams(next); }}>Delete</Button>
                                                </TableCell>
                                            </TableRow>
                                        ))}
                                        {recentExpenses.length === 0 && (
                                            <TableRow>
                                                <TableCell colSpan={6} align="center">No records found</TableCell>
                                            </TableRow>
                                        )}
                                    </TableBody>
                                </Table>
                            </TableContainer>
                            {(expenseFiltered ? recentExpenses.length > expensePageSize : expensePage > 1 || expensePagination.hasMore) && (
                                <Box className="ledger-history-pages">
                                    <Button disabled={expensePage === 1} onClick={() => setExpensePage(page => page - 1)}>Previous</Button>
                                    <Typography component="span">Page {expensePage}{expenseFiltered ? '' : ` of ${Math.max(1, Math.ceil(expensePagination.total / expensePageSize))}`}</Typography>
                                    <Button disabled={expenseFiltered ? expensePage * expensePageSize >= recentExpenses.length : !expensePagination.hasMore} onClick={() => setExpensePage(page => page + 1)}>Next</Button>
                                </Box>
                            )}
                        </CardContent>
                    </Card>
                </Grid>
            </Grid>

            <Snackbar open={!!message} autoHideDuration={6000} onClose={() => setMessage("")}>
                <Alert onClose={() => setMessage("")} severity={severity} sx={{ width: '100%' }}>{message}</Alert>
            </Snackbar>
        </Box>
    );
};

ExpenseForm.propTypes = {
  onSuccess: PropTypes.func,
};

export default ExpenseForm;
