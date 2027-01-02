import { useAppContext } from '../context/dashboardContext';
import EntryDetails from '../workspace/EntryDetails';
import AccountSelect from '../workspace/AccountSelect';
import { readFeatures } from '../workspace/featurePreferences';
import { Link, useSearchParams } from 'react-router-dom';
import AdvancedFilters from '../components/Transactions/AdvancedFilters';
import { apiService } from '../../services/api.js';
import { formatMoney } from '../workspace/money';
import { expenseCategories, withCustomOptions } from '../utils/categoryOptions';
import TagInput from '../workspace/TagInput';
import { useTaxonomy } from '../workspace/useTaxonomy';
import CustomCategoryDialog from '../workspace/CustomCategoryDialog';
import { createWithOfflineFallback, newIdempotencyKey } from '../../offlineQueue';
import { useState, useEffect, useCallback, useRef } from "react";
import {
    TextField,
    Autocomplete,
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
    CalendarMonthOutlined,
    Edit as EditIcon,
    Delete as DeleteIcon
} from '@mui/icons-material';

const ExpenseForm = () => {
  const { revision } = useAppContext();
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

    const { topLevel, subcategoriesOf, tags: knownTags, reload: reloadTaxonomy } = useTaxonomy('expense');
    const [customCategoryOpen, setCustomCategoryOpen] = useState(false);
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
    const [recentExpenses, setRecentExpenses] = useState([]);
    const [totalMonthlyExpense, setTotalMonthlyExpense] = useState(0);
    const [totalAllTimeExpense, setTotalAllTimeExpense] = useState(0);
    const [expensePage, setExpensePage] = useState(1);
    const [expensePageSize, setExpensePageSize] = useState(10);
    const [expensePagination, setExpensePagination] = useState({ total: 0, hasMore: false });
    const [month, setMonth] = useState('');
    const [filters, setFilters] = useState({});
    const [resetKey, setResetKey] = useState(0);
    const requestId = useRef(0);

    const [cards, setCards] = useState([]);
    const onCredit = ['Credit Card', 'Pay Later'].includes(expense.paymentMethod);
    useEffect(() => {
        let active = true;
        apiService.get('/credit-cards').then(result => { if (active) setCards(result.cards); })
            .catch(error => { if (active) { setMessage(error.message); setSeverity('error'); } });
        return () => { active = false; };
    }, [revision]);

    const handleChange = (e) => {
        const { name, value } = e.target;
        setExpense({ ...expense, [name]: value, ...(name === 'paymentMethod' ? { cardId: undefined, accountId: undefined } : {}) });
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        setLoading(true);
        try {
            const payload = { ...expense, idempotencyKey: newIdempotencyKey() };
            if (await createWithOfflineFallback('expense', payload, data => apiService.expense.add(data))) {
                // Phase 6: queue offline; SyncStatus replays with the key.
                window.dispatchEvent(new Event('spendsmart:queued'));
                setMessage("Saved offline — it will sync when you reconnect.");
                setSeverity("success");
                setExpense({ category: "", amount: "", date: "", paymentMethod: "Cash", notes: "", subcategoryId: "", tags: [] });
                setShowForm(false);
                return;
            }
            setMessage("Expense added successfully!");
            setSeverity("success");
            setExpense({ category: "", amount: "", date: "", paymentMethod: "Cash", notes: "", subcategoryId: "", tags: [] });
            setShowForm(false);
            setExpensePage(1);
        } catch (error) {
            setMessage(error.message || "Failed to add expense.");
            setSeverity("error");
        } finally {
            setLoading(false);
        }
    };

    const fetchUserExpenses = useCallback(async (page = expensePage) => {
        try {
            const id = ++requestId.current;
            const data = await apiService.expense.getAll({ ...filters, month, limit: expensePageSize, offset: (page - 1) * expensePageSize });
            if (id !== requestId.current) return;
            if (page > 1 && !data.recentExpenses.length) {
                setExpensePage(Math.max(1, Math.ceil(data.pagination.total / expensePageSize)));
                return;
            }
            setRecentExpenses(data.recentExpenses);
            setExpensePagination({
                total: data.pagination?.total ?? data.recentExpenses.length,
                hasMore: data.pagination?.hasMore ?? false,
                amount: data.matchedAmount,
            });
            setTotalMonthlyExpense(data.totalMonthlyExpenses ?? 0);
            setTotalAllTimeExpense(data.totalExpenses ?? 0);
        } catch (error) {
            setMessage(error.message || 'Could not load entries.');
            setSeverity('error');
        }
    }, [expensePage, month, filters, expensePageSize]);

    useEffect(() => {
        fetchUserExpenses();
    }, [fetchUserExpenses, revision]);

    const clearFilters = () => {
        setMonth('');
        setFilters({});
        setExpensePage(1);
        setResetKey(key => key + 1);
    };

    return (
        <Box>
            <CustomCategoryDialog kind="expense" open={customCategoryOpen}
                onClose={() => setCustomCategoryOpen(false)}
                onCreated={category => {
                    setExpense(prev => ({ ...prev, category, subcategoryId: '' }));
                    reloadTaxonomy();
                }} />
            <header className="history-header">
                <div><h1>Expenses</h1><p>Review purchases, refunds and recorded spending.</p></div>
                <div className="ledger-controls">
                    {readFeatures().planned && <Button component={Link} to="/dashboard/planned" startIcon={<CalendarMonthOutlined />}>
                        Plans &amp; calendar
                    </Button>}
                    <Button variant="contained" startIcon={showForm ? <ClearIcon /> : <AddIcon />}
                        onClick={() => setShowForm(!showForm)} disabled={loading}>
                        {showForm ? 'Cancel' : 'Add expense'}
                    </Button>
                </div>
            </header>
            <dl className="planning-totals expense-totals">
                <div><dt>This month</dt><dd>{formatMoney(totalMonthlyExpense)}</dd></div>
                <div><dt>All time</dt><dd>{formatMoney(totalAllTimeExpense)}</dd></div>
            </dl>
            <Grid container spacing={3}>
                <Grid item xs={12} sx={{ minWidth: 0 }}>
                    <Card>
                        <CardContent>
                            <Typography component="h2" variant="h6" gutterBottom>
                                {showForm ? 'Record an expense' : 'Expense transactions'}
                            </Typography>
                            <Collapse in={showForm}>
                                <Box component="form" onSubmit={handleSubmit} sx={{ mb: 4, p: 2, bgcolor: 'background.default', borderRadius: 2 }}>
                                    <Grid container spacing={2}>
                                        <Grid item xs={12} md={6}>
                                            <Autocomplete
                                                freeSolo
                                                fullWidth
                                                options={withCustomOptions(expenseCategories, ...topLevel.map(item => item.name), expense.category)}
                                                value={expense.category}
                                                onChange={(_event, category) => setExpense(prev => ({ ...prev, category: category || '', subcategoryId: '' }))}
                                                onInputChange={(_event, category) => setExpense(prev => ({ ...prev, category }))}
                                                renderInput={props => <TextField {...props} required label="Category"
                                                    helperText="Choose an existing category or type a custom one." />}
                                            />
                                            <Button size="small" sx={{ mt: 0.5 }} onClick={() => setCustomCategoryOpen(true)}>
                                                + Add custom category
                                            </Button>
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
                                                {["Cash", "Card", "Credit Card", "Pay Later", "UPI", "Bank Transfer"].map(opt => <MenuItem key={opt} value={opt}>{opt === 'Card' ? 'Debit card' : opt}</MenuItem>)}
                                            </TextField>
                                        </Grid>
                                        <Grid item xs={12} sm={6}>
                                            {onCredit ? <TextField select fullWidth required label="Charge to" name="cardId" value={expense.cardId ?? ''} onChange={handleChange} helperText="Manage credit and Pay Later in Accounts">
                                                {cards.filter(card => card.payLater === (expense.paymentMethod === 'Pay Later')).map(card => <MenuItem key={card.id} value={card.id}>{card.name}</MenuItem>)}
                                            </TextField> : <AccountSelect value={expense.accountId} onChange={handleChange} />}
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
                                <TextField select size="small" label="Month" value={month} onChange={e => { setMonth(e.target.value); setExpensePage(1); }} sx={{ minWidth: 150 }}>
                                    <MenuItem value="">All Months</MenuItem>
                                    {Array.from({ length: 12 }, (_, i) => (
                                        <MenuItem key={i + 1} value={i + 1}>{new Date(0, i).toLocaleString('en-US', { month: 'long' })}</MenuItem>
                                    ))}
                                </TextField>
                                <Button variant="outlined" startIcon={<ClearIcon />} onClick={clearFilters}>Clear Filters</Button>
                            </Box>

                            <AdvancedFilters key={resetKey} type="expense" onApply={values => { setFilters(values); setExpensePage(1); }} onClear={clearFilters} topLevel={topLevel} subcategoriesOf={subcategoriesOf} />
                            <div className="ledger-controls" style={{ marginBlock: 12 }}>
                                <Typography role="status" variant="body2">
                                    {expensePagination.total} matching entries · Net across all pages {formatMoney(expensePagination.amount)}
                                </Typography>
                                <TextField select size="small" label="Per page" value={expensePageSize} sx={{ minWidth: 100 }}
                                    onChange={event => { setExpensePageSize(Number(event.target.value)); setExpensePage(1); }}>
                                    {[5, 10, 25, 50].map(size => <MenuItem key={size} value={size}>{size}</MenuItem>)}
                                </TextField>
                            </div>
                            <EntryDetails type="expense" />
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
                                        {recentExpenses.map((row) => (
                                            <TableRow key={row.id} hover onClick={() => viewEntry(row.id)} sx={{ cursor: 'pointer' }}>
                                                <TableCell>{new Date(`${row.date}T00:00:00`).toLocaleDateString()}</TableCell>
                                                <TableCell><Chip label={row.refundOf ? 'Refund · ' + row.category : row.category} color="primary" variant="outlined" size="small" /></TableCell>
                                                <TableCell>{row.paymentMethod}</TableCell>
                                                <TableCell sx={{ color: 'text.secondary', maxWidth: 200 }} noWrap>{row.notes}</TableCell>
                                                <TableCell align="right" sx={{ fontWeight: 'bold', color: row.refundOf ? 'success.main' : 'error.main' }}>
                                                    {row.refundOf && '−'}{formatMoney(row.amount)}
                                                </TableCell>
                                                <TableCell>
                                                    <Button size="small" onClick={event => { event.stopPropagation(); viewEntry(row.id); }}>Details</Button>
                                                    {!row.refundOf && <Button size="small" startIcon={<EditIcon />} onClick={event => { event.stopPropagation(); const next = new URLSearchParams(params); next.set('entry', row.id); next.set('edit', '1'); setParams(next); }}>Edit</Button>}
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
                            {(expensePage > 1 || expensePagination.hasMore) && (
                                <Box className="ledger-history-pages">
                                    <Button disabled={expensePage === 1} onClick={() => setExpensePage(page => page - 1)}>Previous</Button>
                                    <Typography component="span">Page {expensePage}{` of ${Math.max(1, Math.ceil(expensePagination.total / expensePageSize))}`}</Typography>
                                    <Button disabled={!expensePagination.hasMore} onClick={() => setExpensePage(page => page + 1)}>Next</Button>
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

export default ExpenseForm;
