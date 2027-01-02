import { useAppContext } from '../context/dashboardContext';
import EntryDetails from '../workspace/EntryDetails';
import AccountSelect from '../workspace/AccountSelect';
import { useSearchParams } from 'react-router-dom';
import AdvancedFilters from '../components/Transactions/AdvancedFilters';
import { apiService } from '../../services/api.js';
import { formatMoney } from '../workspace/money';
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
    AttachMoney as MoneyIcon,
    Edit as EditIcon,
    Delete as DeleteIcon,
} from '@mui/icons-material';

const IncomeForm = () => {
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

    const { topLevel, subcategoriesOf, tags: knownTags, reload: reloadTaxonomy } = useTaxonomy('income');
    const [customCategoryOpen, setCustomCategoryOpen] = useState(false);
    const [income, setIncome] = useState({
        source: "",
        amount: "",
        date: "",
        paymentMethod: "Bank Transfer",
        notes: "",
        otherSource: "",
        subcategoryId: "",
        tags: [],
    });

    const [loading, setLoading] = useState(false);
    const [message, setMessage] = useState("");
    const [severity, setSeverity] = useState("success");
    const [recentIncome, setRecentIncome] = useState([]);
    const [totalMonthlyIncome, setTotalMonthlyIncome] = useState(0);
    const [totalAllTimeIncome, setTotalAllTimeIncome] = useState(0);
    const [incomePage, setIncomePage] = useState(1);
    const [incomePageSize, setIncomePageSize] = useState(10);
    const [incomePagination, setIncomePagination] = useState({ total: 0, hasMore: false });
    const [month, setMonth] = useState('');
    const [filters, setFilters] = useState({});
    const [resetKey, setResetKey] = useState(0);
    const requestId = useRef(0);

    const handleChange = (e) => {
        const { name, value } = e.target;
        setIncome((prevIncome) => ({
            ...prevIncome,
            [name]: value,
        }));
    };

    // Handle form submission
    const handleSubmit = async (e) => {
        e.preventDefault();
        setLoading(true);
        try {
            const payload = { ...income, source: income.source.trim(), idempotencyKey: newIdempotencyKey() };
            if (await createWithOfflineFallback('income', payload, data => apiService.income.add(data))) {
                // Phase 6: queue offline; SyncStatus replays with the key.
                window.dispatchEvent(new Event('spendsmart:queued'));
                setMessage("Saved offline — it will sync when you reconnect.");
                setSeverity("success");
                setIncome({
                    source: "", amount: "", date: "", paymentMethod: "Bank Transfer",
                    notes: "", otherSource: "", subcategoryId: "", tags: [],
                });
                setShowForm(false);
                return;
            }

            setMessage("Income added successfully!");
            setSeverity("success");
            setIncome({
                source: "",
                amount: "",
                date: "",
                paymentMethod: "Bank Transfer",
                notes: "",
                otherSource: "",
                subcategoryId: "",
                tags: [],
            });
            setShowForm(false);
            setIncomePage(1);

        } catch (error) {
            setMessage(error.message || "Request failed.");
            setSeverity("error");
        } finally {
            setLoading(false);
        }
    };

    const fetchUserIncome = useCallback(async (page = incomePage) => {
        try {
            const id = ++requestId.current;
            const data = await apiService.income.getAll({ ...filters, month, limit: incomePageSize, offset: (page - 1) * incomePageSize });
            if (id !== requestId.current) return;
            if (page > 1 && !data.recentIncome.length) {
                setIncomePage(Math.max(1, Math.ceil(data.pagination.total / incomePageSize)));
                return;
            }
            setRecentIncome(data.recentIncome);
            setIncomePagination({
                total: data.pagination?.total ?? data.recentIncome.length,
                hasMore: data.pagination?.hasMore ?? false,
                amount: data.matchedAmount,
            });
            setTotalMonthlyIncome(data.totalMonthlyIncome ?? 0);
            setTotalAllTimeIncome(data.totalIncome ?? 0);
        } catch (error) {
            setMessage(error.message || 'Could not load entries.');
            setSeverity('error');
        }
    }, [incomePage, month, filters, incomePageSize]);

    useEffect(() => {
        fetchUserIncome();
    }, [fetchUserIncome, revision]);

    const clearFilters = () => {
        setMonth('');
        setFilters({});
        setIncomePage(1);
        setResetKey(key => key + 1);
    };

    return (
        <Box>
            <CustomCategoryDialog kind="income" open={customCategoryOpen}
                onClose={() => setCustomCategoryOpen(false)}
                onCreated={source => {
                    setIncome(prev => ({ ...prev, source, subcategoryId: '' }));
                    reloadTaxonomy();
                }} />
            <Grid container spacing={3}>
                <Grid item xs={12} sm={6}>
                    <Card sx={{ bgcolor: 'success.main', color: 'success.contrastText' }}>
                        <CardContent sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                            <Box>
                                <Typography variant="h6">Total Income (All Time)</Typography>
                                <Typography variant="h3" fontWeight="bold">
                                    {formatMoney(totalAllTimeIncome)}
                                </Typography>
                            </Box>
                            <MoneyIcon sx={{ fontSize: 60, opacity: 0.8 }} />
                        </CardContent>
                    </Card>
                </Grid>
                <Grid item xs={12} sm={6}>
                    <Card sx={{ bgcolor: 'success.light', color: 'success.contrastText' }}>
                        <CardContent sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                            <Box>
                                <Typography variant="h6">This Month&apos;s Income</Typography>
                                <Typography variant="h3" fontWeight="bold">
                                    {formatMoney(totalMonthlyIncome)}
                                </Typography>
                            </Box>
                            <MoneyIcon sx={{ fontSize: 60, opacity: 0.8 }} />
                        </CardContent>
                    </Card>
                </Grid>

                <Grid item xs={12}>
                    <Card>
                        <CardContent>
                            <Box display="flex" justifyContent="space-between" alignItems="center" mb={2}>
                                <Typography variant="h6">Income Transactions</Typography>
                                <Button
                                    variant="contained"
                                    startIcon={showForm ? <ClearIcon /> : <AddIcon />}
                                    onClick={() => setShowForm(!showForm)}
                                    color={showForm ? "error" : "primary"}
                                >
                                    {showForm ? 'Cancel' : 'Add New Income'}
                                </Button>
                            </Box>

                            <Collapse in={showForm}>
                                <Box component="form" onSubmit={handleSubmit} sx={{ mb: 4, p: 2, bgcolor: 'background.default', borderRadius: 2 }}>
                                    <Grid container spacing={2}>
                                        <Grid item xs={12} md={6}>
                                            <Autocomplete freeSolo options={[...new Set(['Salary', 'Freelance', 'Business', 'Rental income', 'Interest', 'Dividends', 'Pension', 'Bonus', 'Gift', 'Refund', 'From Person', ...topLevel.map(item => item.name), ...recentIncome.map(item => item.source)])]}
                                                inputValue={income.source}
                                                onInputChange={(_event, source) => setIncome(old => ({ ...old, source }))}
                                                renderInput={props => <TextField {...props} required label="Income source" helperText="Choose a source or type your own, such as Salary — Company A." />} />
                                            <Button size="small" sx={{ mt: 0.5 }} onClick={() => setCustomCategoryOpen(true)}>
                                                + Add custom income source
                                            </Button>
                                        </Grid>
                                        <Grid item xs={12} md={6}>
                                            <TextField fullWidth label="Amount" name="amount" type="number" inputProps={{ min: '0.01', step: '0.01' }} value={income.amount} onChange={handleChange} required InputProps={{ startAdornment: <InputAdornment position="start">₹</InputAdornment> }} />
                                        </Grid>
                                        <Grid item xs={12} md={6}>
                                            <TextField fullWidth label="Date" name="date" type="date" value={income.date} onChange={handleChange} required InputLabelProps={{ shrink: true }} />
                                        </Grid>
                                        <Grid item xs={12} md={6}>
                                            <TextField select fullWidth label="Payment Method" name="paymentMethod" value={income.paymentMethod} onChange={handleChange}>
                                                {["Bank Transfer", "Cash", "Check"].map(opt => <MenuItem key={opt} value={opt}>{opt}</MenuItem>)}
                                            </TextField>
                                        </Grid>
                                        <Grid item xs={12} sm={6}>
                                            <AccountSelect value={income.accountId} onChange={handleChange} />
                                        </Grid>
                                        <Grid item xs={12} md={6}>
                                            <TextField select fullWidth label="Subcategory (optional)" name="subcategoryId" value={income.subcategoryId} onChange={handleChange}>
                                                <MenuItem value="">None</MenuItem>
                                                {subcategoriesOf(income.source).map(sub => (
                                                    <MenuItem key={sub.id} value={sub.id}>{sub.name}</MenuItem>
                                                ))}
                                            </TextField>
                                        </Grid>
                                        <Grid item xs={12}>
                                            <TagInput value={income.tags} allTags={knownTags}
                                                onChange={tags => setIncome(prev => ({ ...prev, tags }))} label="Tags (optional)" />
                                        </Grid>
                                        <Grid item xs={12}>
                                            <TextField fullWidth label="Notes" name="notes" value={income.notes} onChange={handleChange} multiline rows={2} />
                                        </Grid>
                                        <Grid item xs={12}>
                                            <Button type="submit" variant="contained" fullWidth size="large" disabled={loading}>
                                                {loading ? 'Adding...' : 'Save Income'}
                                            </Button>
                                        </Grid>
                                    </Grid>
                                </Box>
                            </Collapse>

                            <Box sx={{ display: 'flex', gap: 2, mb: 3, flexWrap: 'wrap' }}>
                                <TextField select size="small" label="Month" value={month} onChange={e => { setMonth(e.target.value); setIncomePage(1); }} sx={{ minWidth: 150 }}>
                                    <MenuItem value="">All Months</MenuItem>
                                    {Array.from({ length: 12 }, (_, i) => (
                                        <MenuItem key={i + 1} value={i + 1}>{new Date(0, i).toLocaleString('en-US', { month: 'long' })}</MenuItem>
                                    ))}
                                </TextField>
                                <Button variant="outlined" startIcon={<ClearIcon />} onClick={clearFilters}>Clear Filters</Button>
                            </Box>

                            <AdvancedFilters key={resetKey} type="income" onApply={values => { setFilters(values); setIncomePage(1); }} onClear={clearFilters} topLevel={topLevel} subcategoriesOf={subcategoriesOf} />
                            <div className="ledger-controls" style={{ marginBlock: 12 }}>
                                <Typography role="status" variant="body2">
                                    {incomePagination.total} matching entries · Net across all pages {formatMoney(incomePagination.amount)}
                                </Typography>
                                <TextField select size="small" label="Per page" value={incomePageSize} sx={{ minWidth: 100 }}
                                    onChange={event => { setIncomePageSize(Number(event.target.value)); setIncomePage(1); }}>
                                    {[5, 10, 25, 50].map(size => <MenuItem key={size} value={size}>{size}</MenuItem>)}
                                </TextField>
                            </div>
                            <EntryDetails type="income" />
                            <TableContainer>
                                <Table>
                                    <TableHead>
                                        <TableRow>
                                            <TableCell>Date</TableCell>
                                            <TableCell>Source</TableCell>
                                            <TableCell>Method</TableCell>
                                            <TableCell>Notes</TableCell>
                                            <TableCell align="right">Amount</TableCell>
                                            <TableCell>Actions</TableCell>
                                        </TableRow>
                                    </TableHead>
                                    <TableBody>
                                        {recentIncome.map((row) => (
                                            <TableRow key={row.id} hover onClick={() => viewEntry(row.id)} sx={{ cursor: 'pointer' }}>
                                                <TableCell>{new Date(`${row.date}T00:00:00`).toLocaleDateString()}</TableCell>
                                                <TableCell><Chip label={row.source} color="success" variant="outlined" size="small" /></TableCell>
                                                <TableCell>{row.paymentMethod}</TableCell>
                                                <TableCell sx={{ color: 'text.secondary', maxWidth: 200, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{row.notes}</TableCell>
                                                <TableCell align="right" sx={{ fontWeight: 'bold', color: 'success.main' }}>
                                                    {formatMoney(row.amount)}
                                                </TableCell>
                                                <TableCell>
                                                    <Button size="small" onClick={event => { event.stopPropagation(); viewEntry(row.id); }}>Details</Button>
                                                    <Button size="small" startIcon={<EditIcon />} onClick={event => { event.stopPropagation(); const next = new URLSearchParams(params); next.set('entry', row.id); next.set('edit', '1'); setParams(next); }}>Edit</Button>
                                                    <Button size="small" color="error" startIcon={<DeleteIcon />} onClick={event => { event.stopPropagation(); const next = new URLSearchParams(params); next.set('entry', row.id); next.set('confirmDelete', '1'); setParams(next); }}>Delete</Button>
                                                </TableCell>
                                            </TableRow>
                                        ))}
                                        {recentIncome.length === 0 && (
                                            <TableRow>
                                                <TableCell colSpan={6} align="center">No records found</TableCell>
                                            </TableRow>
                                        )}
                                    </TableBody>
                                </Table>
                            </TableContainer>
                            {(incomePage > 1 || incomePagination.hasMore) && (
                                <Box className="ledger-history-pages">
                                    <Button disabled={incomePage === 1} onClick={() => setIncomePage(page => page - 1)}>Previous</Button>
                                    <Typography component="span">Page {incomePage}{` of ${Math.max(1, Math.ceil(incomePagination.total / incomePageSize))}`}</Typography>
                                    <Button disabled={!incomePagination.hasMore} onClick={() => setIncomePage(page => page + 1)}>Next</Button>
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

export default IncomeForm;
