import RecordList from '../../workspace/RecordList';
import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Box,
  Typography,
  Paper,
  Grid,
  Button,
  IconButton,
  Card,
  CardContent,
  CardActions,
  LinearProgress,
  MenuItem,
  TextField,
  Tooltip,
  Chip
} from '@mui/material';
import { apiService } from '../../../services/api';
import LoadingIndicator from '../common/LoadingIndicator';
import { 
  Add as AddIcon, 
  Edit as EditIcon, 
  Delete as DeleteIcon,
  CheckCircle as CheckCircleIcon,
  AccessTime as AccessTimeIcon
} from '@mui/icons-material';
import { useAppContext } from '../../context/dashboardContext';
import { formatMoney, moneyValue } from '../../workspace/money';
import { SAVINGS_MASK, useSavingsVisibility } from '../../workspace/useSavingsVisibility';
import SavingGoalForm from './SavingGoalForm';
import DeleteConfirmDialog from '../common/DeleteConfirmDialog';

const SavingGoalList = () => {
  const { savingGoals, deleteSavingGoal, revision } = useAppContext();
  // AUDIT-R3: goal amounts are savings — masked until explicitly
  // revealed this visit (same per-visit rule as Accounts/History).
  const { showSavings, setShowSavings, savingsPinDialog } = useSavingsVisibility();
  const amount = value => (showSavings ? formatMoney(value) : SAVINGS_MASK);
  const [openForm, setOpenForm] = useState(false);
  const [selectedGoal, setSelectedGoal] = useState(null);
  const [openDeleteDialog, setOpenDeleteDialog] = useState(false);
  const [goalToDelete, setGoalToDelete] = useState(null);
  // Checkpoint 3.3: emergency-fund coverage calculator (read-only).
  const [coverage, setCoverage] = useState(null);
  const [coverageError, setCoverageError] = useState('');
  const [targetMonths, setTargetMonths] = useState(6);
  const loadCoverage = useCallback(async months => {
    try {
      setCoverage(await apiService.get(`/emergency-fund/coverage?targetMonths=${months}`));
      setCoverageError('');
    } catch (coverageLoadError) {
      setCoverageError(coverageLoadError.message);
    }
  }, []);
  useEffect(() => { loadCoverage(targetMonths); }, [loadCoverage, targetMonths, revision]);

  const handleEdit = (goal) => {
    setSelectedGoal(goal);
    setOpenForm(true);
  };

  const handleDelete = (goal) => {
    setGoalToDelete(goal);
    setOpenDeleteDialog(true);
  };

  const confirmDelete = async () => {
    try {
      await deleteSavingGoal(goalToDelete.id);
      setOpenDeleteDialog(false);
      setGoalToDelete(null);
    } catch (error) {
      setOpenDeleteDialog(false);
      setCoverageError(error.message);
    }
  };

  const handleAddNew = () => {
    setSelectedGoal(null);
    setOpenForm(true);
  };

  const handleCloseForm = () => {
    setOpenForm(false);
    setSelectedGoal(null);
  };

  // Calculate days remaining and format date
  const formatDate = (dateString) => {
    const date = new Date(dateString);
    return date.toLocaleDateString('en-US', {
      year: 'numeric',
      month: 'short',
      day: 'numeric'
    });
  };

  const calculateDaysRemaining = (targetDate) => {
    const today = new Date();
    const target = new Date(targetDate);
    const diffTime = target - today;
    const diffDays = Math.ceil(diffTime / (1000 * 60 * 60 * 24));
    return diffDays;
  };

  return (
    <Box>
      {savingsPinDialog}
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 3 }}>
        <Typography variant="h5" component="h2">
          Saving Goals
        </Typography>
        <Box sx={{ display: 'flex', gap: 1 }}>
          <Button size="small" onClick={() => setShowSavings(value => !value)}>
            {showSavings ? 'Hide savings' : 'Show savings balances'}
          </Button>
          <Button
            variant="contained"
            color="primary"
            startIcon={<AddIcon />}
            onClick={handleAddNew}
          >
            Add New Goal
          </Button>
        </Box>
      </Box>

      <Paper sx={{ p: 3, mb: 3 }}>
        <Typography variant="h6" component="h3" gutterBottom>Emergency fund coverage</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          Essential spend (Bills, utilities, rent/housing, health, transport, education, insurance, food)
          averaged over the last 3 complete months, compared with emergency savings you already hold.
          This is a calculator only — it never changes amounts.
        </Typography>
        <TextField select size="small" label="Target months of cover" value={targetMonths}
          onChange={event => setTargetMonths(Number(event.target.value))} sx={{ minWidth: 180, mb: 2 }}>
          {[3, 6, 9, 12].map(months => <MenuItem key={months} value={months}>{months} months</MenuItem>)}
        </TextField>
        {coverageError && <Alert severity="error">{coverageError}</Alert>}
        {!coverage && !coverageError && <LoadingIndicator label="Calculating coverage…" />}
        {coverage && <Box sx={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
          <Box><Typography variant="body2" color="text.secondary">Average essential / month</Typography>
            <Typography variant="h6">{formatMoney(coverage.averageMonthlyEssential)}</Typography></Box>
          <Box><Typography variant="body2" color="text.secondary">Target ({coverage.targetMonths} months)</Typography>
            <Typography variant="h6">{formatMoney(coverage.targetAmount)}</Typography></Box>
          <Box><Typography variant="body2" color="text.secondary">You currently hold</Typography>
            <Typography variant="h6">{amount(coverage.currentEmergencySavings)}</Typography>
            <Typography variant="caption" color="text.secondary">
              {amount(coverage.goalCurrent)} in emergency goals · {amount(coverage.savingsAccountBalances)} in savings accounts · {amount(coverage.pocketReservedOnSavings)} pocket reserves
            </Typography></Box>
          <Box><Typography variant="body2" color="text.secondary">Coverage / gap</Typography>
            <Typography variant="h6">{showSavings ? coverage.monthsCovered : SAVINGS_MASK} months · gap {amount(coverage.gapAmount)}</Typography></Box>
        </Box>}
      </Paper>

      {savingGoals.length === 0 ? (
        <Paper sx={{ p: 3, textAlign: 'center' }}>
          <Typography variant="body1" color="textSecondary">
            You don&apos;t have any saving goals yet.
          </Typography>
          <Button
            variant="outlined"
            color="primary"
            startIcon={<AddIcon />}
            onClick={handleAddNew}
            sx={{ mt: 2 }}
          >
            Create Your First Saving Goal
          </Button>
        </Paper>
      ) : (
        <RecordList rows={savingGoals} label='goals' text={g => [g.title, g.kind, g.priority]} group={g => g.completed ? 'Completed' : 'In progress'} date={g => g.target_date} amount={showSavings ? g => g.current_amount : undefined}>{page => <Grid container spacing={3}>
          {page.map((goal) => {
            const progressPercentage = moneyValue(goal.target_amount) > 0 ? (moneyValue(goal.current_amount) / moneyValue(goal.target_amount)) * 100 : 0;
            const daysRemaining = calculateDaysRemaining(goal.target_date);
            
            // Determine progress color
            let progressColor = 'primary';
            if (progressPercentage >= 100) progressColor = 'success';
            else if (daysRemaining < 7 && progressPercentage < 90) progressColor = 'error';
            else if (daysRemaining < 14 && progressPercentage < 75) progressColor = 'warning';
            
            return (
              <Grid item xs={12} sm={6} md={4} key={goal.id}>
                <Card 
                  sx={{ 
                    height: '100%', 
                    display: 'flex', 
                    flexDirection: 'column',
                    position: 'relative',
                    ...(goal.completed && {
                      border: '2px solid #4caf50',
                      boxShadow: '0 0 10px rgba(76, 175, 80, 0.5)'
                    })
                  }}
                >
                  {goal.completed && (
                    <Chip
                      icon={<CheckCircleIcon />}
                      label="Completed"
                      color="success"
                      sx={{
                        position: 'absolute',
                        top: 10,
                        right: 10,
                        zIndex: 1
                      }}
                    />
                  )}
                  
                  <CardContent sx={{ flexGrow: 1 }}>
                    <Typography variant="h6" component="h3" gutterBottom>
                      {goal.title}
                    </Typography>
                    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1 }}>
                      <Chip size="small" label={`Priority ${goal.priority ?? 3}`} variant="outlined" />
                      {goal.kind === 'emergency_fund' && <Chip size="small" color="info" label="Emergency fund" />}
                      {goal.pocket_id && <Chip size="small" variant="outlined" label="Pocket linked" />}
                    </Box>
                    {!goal.completed && moneyValue(goal.suggested_monthly) > 0 && showSavings && (
                      <Typography variant="body2" color="text.secondary">
                        Plan: {formatMoney(goal.suggested_monthly)}/month · {goal.months_remaining} month(s) left · {formatMoney(goal.remaining_amount)} to go
                      </Typography>
                    )}
                    
                    <Box sx={{ mt: 2, mb: 1 }}>
                      <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 0.5 }}>
                        <Typography variant="body2" color="text.secondary">
                          Progress
                        </Typography>
                        <Typography variant="body2" fontWeight="bold">
                          {progressPercentage.toFixed(0)}%
                        </Typography>
                      </Box>
                      <LinearProgress 
                        variant="determinate" 
                        value={Math.min(progressPercentage, 100)} 
                        color={progressColor}
                        sx={{ height: 8, borderRadius: 4 }}
                      />
                    </Box>
                    
                    <Box sx={{ display: 'flex', justifyContent: 'space-between', mt: 2 }}>
                      <Box>
                        <Typography variant="body2" color="text.secondary">
                          Saved
                        </Typography>
                        <Typography variant="body1" fontWeight="medium">
                          {amount(goal.current_amount)}
                        </Typography>
                      </Box>
                      <Box>
                        <Typography variant="body2" color="text.secondary" align="right">
                          Target
                        </Typography>
                        <Typography variant="body1" fontWeight="medium" align="right">
                          {amount(goal.target_amount)}
                        </Typography>
                      </Box>
                    </Box>
                    
                    <Box sx={{ mt: 2 }}>
                      <Typography variant="body2" color="text.secondary">
                        Target Date
                      </Typography>
                      <Box sx={{ display: 'flex', alignItems: 'center', mt: 0.5 }}>
                        <AccessTimeIcon fontSize="small" sx={{ mr: 0.5, color: 'text.secondary' }} />
                        <Typography variant="body2">
                          {formatDate(goal.target_date)}
                          {!goal.completed && daysRemaining > 0 && (
                            <Typography 
                              component="span" 
                              variant="body2" 
                              sx={{ 
                                ml: 1,
                                color: daysRemaining < 7 ? 'error.main' : 'text.secondary',
                                fontWeight: daysRemaining < 7 ? 'bold' : 'normal'
                              }}
                            >
                              ({daysRemaining} days left)
                            </Typography>
                          )}
                        </Typography>
                      </Box>
                    </Box>
                  </CardContent>
                  
                  <CardActions>
                    <Tooltip title="Edit">
                      <IconButton onClick={() => handleEdit(goal)} size="small">
                        <EditIcon fontSize="small" />
                      </IconButton>
                    </Tooltip>
                    <Tooltip title="Delete">
                      <IconButton onClick={() => handleDelete(goal)} size="small">
                        <DeleteIcon fontSize="small" />
                      </IconButton>
                    </Tooltip>
                  </CardActions>
                </Card>
              </Grid>
            );
          })}
        </Grid>}</RecordList>
      )}

      {/* Saving Goal Form Dialog */}
      <SavingGoalForm
        open={openForm}
        onClose={handleCloseForm}
        goal={selectedGoal}
      />

      {/* Delete Confirmation Dialog */}
      <DeleteConfirmDialog
        open={openDeleteDialog}
        onClose={() => setOpenDeleteDialog(false)}
        onConfirm={confirmDelete}
        title="Delete Saving Goal"
        content={`Are you sure you want to delete the "${goalToDelete?.title}" saving goal?`}
      />
    </Box>
  );
};

export default SavingGoalList;