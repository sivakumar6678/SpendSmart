import { Link } from 'react-router-dom';
import { inclusivePeriodEnd, localDate } from '../../workspace/ledger';
import RecordList from '../../workspace/RecordList';
import { useState } from 'react';
import {
  Alert,
  Box,
  Typography,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  IconButton,
  Button,
  LinearProgress,
  Tooltip,
  FormControl,
  InputLabel,
  Select,
  MenuItem,
  Grid
} from '@mui/material';
import { Edit as EditIcon, Delete as DeleteIcon, Add as AddIcon } from '@mui/icons-material';
import { useAppContext } from '../../context/dashboardContext';
import { formatMoney, toMinorUnits } from '../../workspace/money';
import BudgetForm from './BudgetForm';
import DeleteConfirmDialog from '../common/DeleteConfirmDialog';

const BudgetList = () => {
  const { wallet, budgets, deleteBudget, rolloverBudget } = useAppContext();
  const [rolloverError, setRolloverError] = useState('');
  const [rollingId, setRollingId] = useState(0);
  const [openForm, setOpenForm] = useState(false);
  const [selectedBudget, setSelectedBudget] = useState(null);
  const [openDeleteDialog, setOpenDeleteDialog] = useState(false);
  const [budgetToDelete, setBudgetToDelete] = useState(null);
  const [month, setMonth] = useState(new Date().getMonth() + 1);
  const [year, setYear] = useState(new Date().getFullYear());

  const handleEdit = (budget) => {
    setSelectedBudget(budget);
    setOpenForm(true);
  };

  const handleDelete = (budget) => {
    setBudgetToDelete(budget);
    setOpenDeleteDialog(true);
  };

  const handleRollover = async (budget) => {
    setRolloverError('');
    setRollingId(budget.id);
    try {
      await rolloverBudget(budget.id);
    } catch (error) {
      setRolloverError(error.message);
    } finally {
      setRollingId(0);
    }
  };

  const confirmDelete = async () => {
    try {
      await deleteBudget(budgetToDelete.id);
      setOpenDeleteDialog(false);
      setBudgetToDelete(null);
    } catch (error) {
      setOpenDeleteDialog(false);
      setRolloverError(error.message);
    }
  };

  const handleAddNew = () => {
    setSelectedBudget(null);
    setOpenForm(true);
  };

  const handleCloseForm = () => {
    setOpenForm(false);
    setSelectedBudget(null);
  };

  const handleMonthChange = (event) => {
    setMonth(event.target.value);
  };

  const handleYearChange = (event) => {
    setYear(event.target.value);
  };

  // Include custom, weekly and salary windows spanning a month boundary.
  const start = localDate(new Date(year, month - 1, 1));
  const end = localDate(new Date(year, month, 1));
  const accountName = id => {
    const account = wallet?.accounts.find(item => item.id === id);
    return account?.kind === 'savings' ? 'Savings (hidden)' : account?.name;
  };
  const filteredBudgets = budgets.filter(
    budget => budget.periodStart < end && budget.periodEnd > start
  );

  const months = [
    { value: 1, label: 'January' },
    { value: 2, label: 'February' },
    { value: 3, label: 'March' },
    { value: 4, label: 'April' },
    { value: 5, label: 'May' },
    { value: 6, label: 'June' },
    { value: 7, label: 'July' },
    { value: 8, label: 'August' },
    { value: 9, label: 'September' },
    { value: 10, label: 'October' },
    { value: 11, label: 'November' },
    { value: 12, label: 'December' }
  ];

  const years = [...new Set([...budgets.map(b => b.year), ...Array.from({ length: 11 }, (_, i) => new Date().getFullYear() - 5 + i)])].sort((a, b) => a - b);

  return (
    <Box>
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 3 }}>
        <Typography variant="h5" component="h2">
          Budget Planning
        </Typography>
        <Button
          variant="contained"
          color="primary"
          startIcon={<AddIcon />}
          onClick={handleAddNew}
        >
          Add New Budget
        </Button>
      </Box>

      <Grid container spacing={2} sx={{ mb: 3 }}>
        <Grid item xs={12} sm={6} md={4}>
          <FormControl fullWidth>
            <InputLabel id="month-select-label">Month</InputLabel>
            <Select
              labelId="month-select-label"
              value={month}
              label="Month"
              onChange={handleMonthChange}
            >
              {months.map((m) => (
                <MenuItem key={m.value} value={m.value}>{m.label}</MenuItem>
              ))}
            </Select>
          </FormControl>
        </Grid>
        <Grid item xs={12} sm={6} md={4}>
          <FormControl fullWidth>
            <InputLabel id="year-select-label">Year</InputLabel>
            <Select
              labelId="year-select-label"
              value={year}
              label="Year"
              onChange={handleYearChange}
            >
              {years.map((y) => (
                <MenuItem key={y} value={y}>{y}</MenuItem>
              ))}
            </Select>
          </FormControl>
        </Grid>
      </Grid>

      {rolloverError && <Alert severity="error" sx={{ mb: 2 }}>{rolloverError}</Alert>}
      {filteredBudgets.length === 0 ? (
        <Paper sx={{ p: 3, textAlign: 'center' }}>
          <Typography variant="body1" color="textSecondary">
            No budgets found for {months.find(m => m.value === month)?.label} {year}.
          </Typography>
          <Button
            variant="outlined"
            color="primary"
            startIcon={<AddIcon />}
            onClick={handleAddNew}
            sx={{ mt: 2 }}
          >
            Create Your First Budget
          </Button>
        </Paper>
      ) : (
        <RecordList rows={filteredBudgets} label='budgets' key={[month, year].join('-')} text={b => [b.category || 'Total budget', b.subcategory, b.eventLabel, b.periodKind, accountName(b.accountId)]} group={b => toMinorUnits(b.remaining) < 0n ? 'Over budget' : 'Within budget'} amount={b => b.remaining}>{page => <TableContainer component={Paper}>
          <Table>
            <TableHead>
              <TableRow>
                <TableCell>Category</TableCell>
                <TableCell align="right">Budgeted</TableCell>
                <TableCell align="right">Spent</TableCell>
                <TableCell align="right">Remaining</TableCell>
                <TableCell>Progress</TableCell>
                <TableCell align="center">Actions</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {page.map((budget) => {
                const filters = new URLSearchParams({
                  type: budget.accountId ? 'purchases' : 'spending',
                  start: budget.periodStart, end: inclusivePeriodEnd(budget.periodEnd),
                });
                if (budget.accountId) filters.set('accountId', budget.accountId);
                if (budget.category) filters.set('label', budget.category);
                if (budget.subcategoryId) filters.set('subcategory', budget.subcategoryId);
                // AUDIT-R2: keep exact decimal strings for display;
                // comparisons run on integer minor units.
                const spent = budget.spent ?? '0.00';
                const carried = budget.carriedFromPrevious ?? '0.00';
                const effective = budget.effectiveAmount ?? budget.effectiveLimit ?? budget.amount;
                const remaining = budget.remaining ?? effective;
                const hasCarried = toMinorUnits(carried) > 0n;
                const isOver = toMinorUnits(remaining) < 0n;
                const percentage = budget.percentage || 0;
                
                // Determine color based on percentage
                let progressColor = 'success';
                if (percentage >= 90) progressColor = 'error';
                else if (percentage >= 75) progressColor = 'warning';
                
                return (
                  <TableRow key={budget.id}>
                    <TableCell>{budget.category || 'Total Budget'}
                      {budget.periodKind && budget.periodKind !== 'monthly' ? ` · ${budget.periodKind === 'event' && budget.eventLabel ? budget.eventLabel : budget.periodKind}` : ''}
                      {budget.subcategory ? ` · ${budget.subcategory}` : ''}
                      {hasCarried ? ` (incl. ${formatMoney(carried)} carried)` : ''}
                      <Typography variant="caption" display="block">
                        {budget.accountId && accountName(budget.accountId) + ' · '}{budget.periodStart} to {inclusivePeriodEnd(budget.periodEnd)}
                      </Typography>
                    </TableCell>
                    <TableCell align="right">{formatMoney(budget.amount)}{hasCarried ? <Typography variant="caption" display="block" color="text.secondary">+ {formatMoney(carried)} carried = {formatMoney(effective)}</Typography> : null}</TableCell>
                    <TableCell align="right"><Link to={'/dashboard/history?' + filters}>{formatMoney(spent)}</Link></TableCell>
                    <TableCell align="right">
                      <Typography
                        color={isOver ? 'error' : 'inherit'}
                        fontWeight={isOver ? 'bold' : 'normal'}
                      >
                        {formatMoney(remaining)}
                      </Typography>
                    </TableCell>
                    <TableCell>
                      <Box sx={{ display: 'flex', alignItems: 'center' }}>
                        <Box sx={{ width: '100%', mr: 1 }}>
                          <LinearProgress 
                            variant="determinate" 
                            value={Math.max(0, Math.min(percentage, 100))}
                            color={progressColor}
                            sx={{ height: 10, borderRadius: 5 }}
                          />
                        </Box>
                        <Box sx={{ minWidth: 35 }}>
                          <Typography variant="body2" color="text.secondary">
                            {percentage.toFixed(0)}%
                          </Typography>
                        </Box>
                      </Box>
                    </TableCell>
                    <TableCell align="center">
                      <Button size="small" disabled={budget.periodKind !== 'monthly' || toMinorUnits(remaining) <= 0n || rollingId === budget.id}
                        onClick={() => handleRollover(budget)}>
                        {rollingId === budget.id ? 'Carrying…' : 'Carry to next month'}
                      </Button>
                      <Tooltip title="Edit">
                        <IconButton onClick={() => handleEdit(budget)} size="small">
                          <EditIcon fontSize="small" />
                        </IconButton>
                      </Tooltip>
                      <Tooltip title="Delete">
                        <IconButton onClick={() => handleDelete(budget)} size="small">
                          <DeleteIcon fontSize="small" />
                        </IconButton>
                      </Tooltip>
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </TableContainer>}</RecordList>
      )}

      {/* Budget Form Dialog */}
      <BudgetForm
        open={openForm}
        onClose={handleCloseForm}
        budget={selectedBudget}
      />

      {/* Delete Confirmation Dialog */}
      <DeleteConfirmDialog
        open={openDeleteDialog}
        onClose={() => setOpenDeleteDialog(false)}
        onConfirm={confirmDelete}
        title="Delete Budget"
        content={`Are you sure you want to delete the ${budgetToDelete?.category || 'total'} budget?`}
      />
    </Box>
  );
};

export default BudgetList;