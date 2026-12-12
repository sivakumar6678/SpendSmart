import React from 'react';
import {
  Box,
  Typography,
  Paper,
  Grid,
  Card,
  CardContent,
  Divider,
  Chip,
  CircularProgress
} from '@mui/material';
import {
  Warning as WarningIcon,
  Info as InfoIcon,
  Lightbulb as LightbulbIcon,
  CheckCircle as CheckCircleIcon
} from '@mui/icons-material';
import { useAppContext } from '../../context/dashboardContext';
import { useEffect, useState } from 'react';
import { Alert, Button, TextField } from '@mui/material';
import { apiService } from '../../../services/api';
import { formatMoney } from '../../workspace/money';

const FinancialInsights = () => {
  const { insights, loading } = useAppContext();
  // Phase 5 (Module 04): forecasts, safe-to-spend, health, summaries,
  // affordability simulator — all estimates labeled, nothing posted.
  const [forecast, setForecast] = useState(null);
  const [safe, setSafe] = useState(null);
  const [health, setHealth] = useState(null);
  const [summaries, setSummaries] = useState(null);
  const [simAmount, setSimAmount] = useState('');
  const [simResult, setSimResult] = useState(null);
  useEffect(() => {
    let active = true;
    Promise.allSettled([
      apiService.get('/intelligence/forecast'),
      apiService.get('/intelligence/safe-to-spend'),
      apiService.get('/intelligence/health-score'),
      apiService.get('/intelligence/summaries'),
    ]).then(([f, s, h, sum]) => {
      if (!active) return;
      if (f.status === 'fulfilled') setForecast(f.value);
      if (s.status === 'fulfilled') setSafe(s.value);
      if (h.status === 'fulfilled') setHealth(h.value);
      if (sum.status === 'fulfilled') setSummaries(sum.value.summaries);
    });
    return () => { active = false; };
  }, []);
  const runSimulator = async () => {
    try {
      setSimResult(await apiService.post('/intelligence/simulator/affordability', {
        amount: simAmount,
      }));
    } catch (e) {
      setSimResult({ error: e.message });
    }
  };

  if (loading) {
    return (
      <Box sx={{ display: 'flex', justifyContent: 'center', mt: 4 }}>
        <CircularProgress />
      </Box>
    );
  }

  if (!insights || insights.length === 0) {
    return (
      <Paper sx={{ p: 3, textAlign: 'center' }}>
        <Typography variant="body1" color="textSecondary">
          No financial insights available yet. Add more transactions to get personalized insights.
        </Typography>
      </Paper>
    );
  }

  // Group insights by type
  const groupedInsights = insights.reduce((acc, insight) => {
    if (!acc[insight.type]) {
      acc[insight.type] = [];
    }
    acc[insight.type].push(insight);
    return acc;
  }, {});

  // Get icon and color based on insight type
  const getInsightProps = (type) => {
    switch (type) {
      case 'warning':
        return { icon: <WarningIcon />, color: 'error', label: 'Warning' };
      case 'suggestion':
        return { icon: <LightbulbIcon />, color: 'info', label: 'Suggestion' };
      case 'positive':
        return { icon: <CheckCircleIcon />, color: 'success', label: 'Positive' };
      case 'information':
        return { icon: <InfoIcon />, color: 'primary', label: 'Information' };
      case 'ai_suggestion':
        return { icon: <LightbulbIcon />, color: 'secondary', label: 'AI Suggestion' };
      default:
        return { icon: <InfoIcon />, color: 'default', label: 'Insight' };
    }
  };

  return (
    <Box>
      <Typography variant="h5" component="h2" gutterBottom>
        Financial Insights
      </Typography>

      {/* Phase 5 panels (estimates, labeled; actuals below unchanged). */}
      {forecast && <Paper sx={{ p: 3, mb: 3 }}>
        <Typography variant="h6" gutterBottom>Month-end forecast (estimate)</Typography>
        <Typography variant="body2">
          Forecast expenses {formatMoney(forecast.forecastExpenses)} ({forecast.forecastExpensesBasis}) ·
          forecast income {formatMoney(forecast.forecastIncome)} ({forecast.forecastIncomeBasis}) ·
          forecast month-end balance {formatMoney(forecast.forecastMonthEndBalance)}
        </Typography>
        {forecast.insufficientData?.map(line => (
          <Alert key={line} severity="info" sx={{ mt: 1 }}>{line}</Alert>
        ))}
        <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>
          {forecast.assumptions.join(' ')}
        </Typography>
        {forecast.budgetExhaustion?.filter(b => b.willExceed).map(b => (
          <Typography key={b.budgetId} variant="body2" color="error">
            {b.category} budget projected {formatMoney(b.projected)} vs limit {formatMoney(b.effectiveLimit)}
            {b.exhaustedOn ? ` — pace exhausts it around ${b.exhaustedOn}` : ''}
          </Typography>
        ))}
      </Paper>}

      {safe && <Paper sx={{ p: 3, mb: 3 }}>
        <Typography variant="h6" gutterBottom>Safe to spend (next {safe.horizonDays} days)</Typography>
        <Typography variant="body2">
          {formatMoney(safe.safeToSpend)} ({formatMoney(safe.dailyAllowance)}/day) · Available {formatMoney(safe.available)} ·
          Obligations {formatMoney(safe.obligationsTotal)} · Essential reserve {formatMoney(safe.essentialReserve)}
          {safe.overCommitted ? ' — upcoming commitments exceed available funds.' : ''}
        </Typography>
      </Paper>}

      {health && <Paper sx={{ p: 3, mb: 3 }}>
        <Typography variant="h6" gutterBottom>Financial health score</Typography>
        {health.score === null
          ? <Typography variant="body2">{health.reason}</Typography>
          : <>
            <Typography variant="h4">{health.score}<Typography component="span" variant="body2" color="text.secondary"> / 100</Typography></Typography>
            {health.factors.map(f => (
              <Typography key={f.name} variant="body2">
                {f.name}: {f.points}/{f.maxPoints} — {f.detail}
              </Typography>
            ))}
          </>}
      </Paper>}

      {summaries && <Paper sx={{ p: 3, mb: 3 }}>
        <Typography variant="h6" gutterBottom>Recorded summaries (actuals)</Typography>
        {Object.entries(summaries).map(([label, s]) => (
          <Typography key={label} variant="body2">
            {label}: income {formatMoney(s.income)} · expenses {formatMoney(s.expenses)} · net {formatMoney(s.net)}
          </Typography>
        ))}
      </Paper>}

      <Paper sx={{ p: 3, mb: 3 }}>
        <Typography variant="h6" gutterBottom>Affordability simulator (what-if only)</Typography>
        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
          <TextField size="small" label="Hypothetical amount" type="number" value={simAmount}
            onChange={e => setSimAmount(e.target.value)} inputProps={{ min: 0, step: '0.01' }} />
          <Button variant="contained" onClick={runSimulator}>Simulate</Button>
        </Box>
        {simResult?.error && <Alert severity="error" sx={{ mt: 1 }}>{simResult.error}</Alert>}
        {simResult && !simResult.error && (
          <Typography variant="body2" sx={{ mt: 1 }}>
            Balance {formatMoney(simResult.balanceBefore)} → {formatMoney(simResult.balanceAfter)} ·
            Month spend {formatMoney(simResult.monthSpendBefore)} → {formatMoney(simResult.monthSpendAfter)} ·
            {simResult.affordable ? ' affordable on current balance' : ' would overdraw available funds'}
          </Typography>
        )}
      </Paper>

      <Grid container spacing={3}>
        {Object.entries(groupedInsights).map(([type, typeInsights]) => (
          <React.Fragment key={type}>
            {typeInsights.map((insight, index) => {
              const { icon, color, label } = getInsightProps(insight.type);
              
              return (
                <Grid item xs={12} md={6} key={`${type}-${index}`}>
                  <Card>
                    <CardContent>
                      <Box sx={{ display: 'flex', alignItems: 'center', mb: 2 }}>
                        <Chip 
                          icon={icon} 
                          label={label} 
                          color={color} 
                          size="small" 
                          sx={{ mr: 1 }}
                        />
                        <Typography variant="h6" component="h3">
                          {insight.title}
                        </Typography>
                      </Box>
                      <Divider sx={{ mb: 2 }} />
                      <Typography variant="body1">
                        {insight.description}
                      </Typography>
                    </CardContent>
                  </Card>
                </Grid>
              );
            })}
          </React.Fragment>
        ))}
      </Grid>
    </Box>
  );
};

export default FinancialInsights;