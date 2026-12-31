import PropTypes from 'prop-types';
import EntryDetails from '../workspace/EntryDetails';
import AccountSelect from '../workspace/AccountSelect';
import { useSearchParams } from 'react-router-dom';
import AdvancedFilters from '../components/Transactions/AdvancedFilters';
import { apiService } from '../../services/api.js';
import { formatMoney } from '../workspace/money';
import TagInput from '../workspace/TagInput';
import { useTaxonomy } from '../workspace/useTaxonomy';
import { isOnline, newIdempotencyKey, queueCreate } from '../../offlineQueue';
import { useState, useEffect } from "react";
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

const IncomeForm = ({ onSuccess }) => {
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

    const { subcategoriesOf, tags: knownTags } = useTaxonomy('income');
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
    const [originalIncome, setOriginalIncome] = useState([]);
    const [recentIncome, setRecentIncome] = useState([]);
    const [totalMonthlyIncome, setTotalMonthlyIncome] = useState(0);
    const [totalAllTimeIncome, setTotalAllTimeIncome] = useState(0);
    const [incomePage, setIncomePage] = useState(1);
    const incomePageSize = 10;
    const [incomePagination, setIncomePagination] = useState({ total: 0, hasMore: false });
    const [incomeFiltered, setIncomeFiltered] = useState(false);
    const [filters, setFilters] = useState({
        month: '',
        category: '',
        paymentMethod: '',
    });

    // Handle input changes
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
            if (!isOnline()) {
                // Phase 6: queue offline; SyncStatus replays with the key.
                await queueCreate('income', payload);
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
            await apiService.income.add(payload);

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
            fetchUserIncome(); // Refresh local data
            if (onSuccess) onSuccess(); // Notify parent to refresh global data if needed

        } catch (error) {
            setMessage(error.message || "Request failed.");
            setSeverity("error");
        } finally {
            setLoading(false);
        }
    };

    const fetchUserIncome = async (page = incomePage) => {
        try {
            const data = await apiService.income.getAll({ limit: incomePageSize, offset: (page - 1) * incomePageSize });
            setOriginalIncome(data.recentIncome);
            setRecentIncome(data.recentIncome);
            setIncomePagination({
                total: data.pagination?.total ?? data.recentIncome.length,
                hasMore: data.pagination?.hasMore ?? false,
            });
            setTotalMonthlyIncome(data.totalMonthlyIncome ?? 0);
            setTotalAllTimeIncome(data.totalIncome ?? 0);
        } catch (error) {
            console.error(error);
        }
    };

    useEffect(() => {
        if (!incomeFiltered) fetchUserIncome(incomePage);
    }, [incomePage, incomeFiltered]);

    const handleResetFilters = () => {
        setFilters({ month: '', category: '', paymentMethod: '' });
        setIncomeFiltered(false);
        setIncomePage(1);
        fetchUserIncome(1);
    };

    const handleFilterChange = (e, type) => {
        const value = e.target.value;
        const newFilters = { ...filters, [type]: value };
        setFilters(newFilters);

        let filtered = [...originalIncome];
        if (newFilters.month) {
            filtered = filtered.filter(item => new Date(item.date).getMonth() + 1 === parseInt(newFilters.month));
        }
        if (newFilters.category) {
            filtered = filtered.filter(item => item.source === newFilters.category);
        }
        if (newFilters.paymentMethod) {
            filtered = filtered.filter(item => item.paymentMethod === newFilters.paymentMethod);
        }
        setIncomeFiltered(true);
        setRecentIncome(filtered);
        setIncomePage(1);
    };

    return (
        <Box>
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
                                            <Autocomplete freeSolo options={[...new Set(['Salary', 'Freelance', 'Business', 'Rental income', 'Interest', 'Dividends', 'Pension', 'Bonus', 'Gift', 'Refund', 'From Person', ...originalIncome.map(item => item.source)])]}
                                                inputValue={income.source}
                                                onInputChange={(_event, source) => setIncome(old => ({ ...old, source }))}
                                                renderInput={props => <TextField {...props} required label="Income source" helperText="Choose a source or type your own, such as Salary — Company A." />} />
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
                                <TextField select size="small" label="Month" value={filters.month} onChange={(e) => handleFilterChange(e, 'month')} sx={{ minWidth: 150 }}>
                                    <MenuItem value="">All Months</MenuItem>
                                    {Array.from({ length: 12 }, (_, i) => (
                                        <MenuItem key={i + 1} value={i + 1}>{new Date(0, i).toLocaleString('en-US', { month: 'long' })}</MenuItem>
                                    ))}
                                </TextField>
                                <Button variant="outlined" startIcon={<ClearIcon />} onClick={handleResetFilters}>Clear Filters</Button>
                            </Box>

                            <AdvancedFilters type="income" onFilterResults={results => { setIncomeFiltered(true); setRecentIncome(results); setIncomePage(1); }} onClear={() => { setIncomeFiltered(false); setIncomePage(1); fetchUserIncome(1); }} />
                            <EntryDetails type="income" onChange={async () => { await fetchUserIncome(); await onSuccess?.(); }} />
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
                                        {recentIncome.slice(incomeFiltered ? (incomePage - 1) * incomePageSize : 0, incomeFiltered ? incomePage * incomePageSize : recentIncome.length).map((row) => (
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
                            {(incomeFiltered ? recentIncome.length > incomePageSize : incomePage > 1 || incomePagination.hasMore) && (
                                <Box className="ledger-history-pages">
                                    <Button disabled={incomePage === 1} onClick={() => setIncomePage(page => page - 1)}>Previous</Button>
                                    <Typography component="span">Page {incomePage}{incomeFiltered ? '' : ` of ${Math.max(1, Math.ceil(incomePagination.total / incomePageSize))}`}</Typography>
                                    <Button disabled={incomeFiltered ? incomePage * incomePageSize >= recentIncome.length : !incomePagination.hasMore} onClick={() => setIncomePage(page => page + 1)}>Next</Button>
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

IncomeForm.propTypes = {
  onSuccess: PropTypes.func,
};

export default IncomeForm;
