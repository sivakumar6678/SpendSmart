import PropTypes from 'prop-types';
import { formatMoney, moneyValue, differenceMoney, sumMoney } from '../workspace/money';
import {
  Typography,
  Box,
  Grid,
  Card,
  CardContent,
  CardHeader,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Chip,
  Skeleton,
  Avatar
} from '@mui/material';
import {
  TrendingUp as TrendingUpIcon,
  TrendingDown as TrendingDownIcon,
  AccountBalance as AccountBalanceIcon,
  Savings as SavingsIcon
} from '@mui/icons-material';
import { Bar, Doughnut } from 'react-chartjs-2';
import { Chart as ChartJS, CategoryScale, LinearScale, BarElement, ArcElement, LineElement, PointElement, Title, Tooltip, Legend } from 'chart.js';

// Register Chart.js components
ChartJS.register(CategoryScale, LinearScale, BarElement, ArcElement, LineElement, PointElement, Title, Tooltip, Legend);

const DashboardOverview = ({ incomeData, expenseData, userData, isLoading }) => {

  // Calculate summary statistics
  const calculateStats = () => {
    const totalIncome = moneyValue(incomeData?.totalIncome ?? 0);
    const totalExpenses = moneyValue(expenseData?.totalExpenses ?? 0);
    const monthlyIncome = moneyValue(incomeData?.totalMonthlyIncome ?? 0);
    const monthlyExpenses = moneyValue(expenseData?.totalMonthlyExpenses ?? 0);
    const balance = userData?.accountBalance !== undefined && userData?.accountBalance !== null ? moneyValue(userData.accountBalance) : differenceMoney(totalIncome, totalExpenses);
    const savingsRate = monthlyIncome > 0 ? ((monthlyIncome - monthlyExpenses) / monthlyIncome) * 100 : 0;

    return {
      balance,
      monthlyIncome,
      monthlyExpenses,
      savingsRate
    };
  };

  const stats = calculateStats();

  // Helper function to process data
  const aggregateData = (data, categoryKey, amountKey = 'amount') => {
    return (data || []).reduce((acc, item) => {
      const key = item[categoryKey];
      if (key) acc[key] = sumMoney(acc[key] || 0, item[amountKey]);
      return acc;
    }, {});
  };

  const incomeCategories = aggregateData(incomeData?.recentIncome, 'source');
  const expenseCategories = aggregateData(expenseData?.recentExpenses, 'category');

  const chartColors = [
    '#2E3B55', '#10B981', '#3B82F6', '#F59E0B', '#EF4444', '#8B5CF6', '#EC4899', '#6366F1'
  ];

  const incomeChartData = {
    labels: Object.keys(incomeCategories),
    datasets: [{
      label: 'Income',
      data: Object.values(incomeCategories),
      backgroundColor: chartColors,
      borderRadius: 4,
    }],
  };

  const expenseChartData = {
    labels: Object.keys(expenseCategories),
    datasets: [{
      label: 'Expenses',
      data: Object.values(expenseCategories),
      backgroundColor: chartColors,
      borderWidth: 0,
    }],
  };

  const chartOptions = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { position: 'bottom' }
    }
  };

  // Stats Card Component
  const StatCard = ({ title, value, subtitle, icon: Icon, color, trend }) => (
    <Card sx={{ height: '100%' }}>
      <CardContent>
        <Box sx={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between' }}>
          <Box>
            <Typography color="textSecondary" gutterBottom variant="overline">
              {title}
            </Typography>
            <Typography variant="h4" component="div" sx={{ fontWeight: 'bold' }}>
              {isLoading ? <Skeleton width={120} /> : value}
            </Typography>
            {trend && (
              <Box sx={{ display: 'flex', alignItems: 'center', mt: 1 }}>
                {trend > 0 ? (
                  <TrendingUpIcon sx={{ color: 'success.main', fontSize: 16, mr: 0.5 }} />
                ) : (
                  <TrendingDownIcon sx={{ color: 'error.main', fontSize: 16, mr: 0.5 }} />
                )}
                <Typography variant="caption" color={trend > 0 ? 'success.main' : 'error.main'}>
                  {Math.abs(trend)}% from last month
                </Typography>
              </Box>
            )}
            {subtitle && (
              <Typography variant="caption" color="textSecondary" sx={{ mt: 0.5, display: 'block' }}>
                {subtitle}
              </Typography>
            )}
          </Box>
          <Avatar sx={{ bgcolor: `${color}.light`, color: `${color}.dark` }}>
            <Icon />
          </Avatar>
        </Box>
      </CardContent>
    </Card>
  );

  StatCard.propTypes = {
    title: PropTypes.string,
    value: PropTypes.node,
    subtitle: PropTypes.node,
    icon: PropTypes.elementType,
    color: PropTypes.string,
    trend: PropTypes.number,
  };

  const RecentTransactionsTable = ({ data, type }) => (
    <TableContainer>
      <Table size="small">
        <TableHead>
          <TableRow>
            <TableCell>Date</TableCell>
            <TableCell>Category</TableCell>
            <TableCell align="right">Amount</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {(data || []).slice(0, 5).map((row, index) => (
            <TableRow key={index} hover>
              <TableCell>{row.date}</TableCell>
              <TableCell>
                <Chip
                  label={type === 'income' ? row.source : row.category}
                  size="small"
                  color={type === 'income' ? 'success' : 'primary'}
                  variant="outlined"
                />
              </TableCell>
              <TableCell align="right" sx={{ fontWeight: 'bold', color: type === 'income' ? 'success.main' : 'error.main' }}>
                {formatMoney(row.amount)}
              </TableCell>
            </TableRow>
          ))}
          {(!data || data.length === 0) && (
            <TableRow>
              <TableCell colSpan={3} align="center">No recent transactions</TableCell>
            </TableRow>
          )}
        </TableBody>
      </Table>
    </TableContainer>
  );

  RecentTransactionsTable.propTypes = {
    data: PropTypes.arrayOf(PropTypes.object),
    type: PropTypes.oneOf(['income', 'expense']),
  };

  return (
    <Grid container spacing={3}>
      {/* Summary Stats Cards */}
      <Grid item xs={12} sm={6} md={3}>
        <StatCard
          title="Current Balance"
          value={formatMoney(stats.balance)}
          icon={AccountBalanceIcon}
          color="primary"
        />
      </Grid>
      <Grid item xs={12} sm={6} md={3}>
        <StatCard
          title="Monthly Income"
          value={formatMoney(stats.monthlyIncome)}
          icon={TrendingUpIcon}
          color="success"
        />
      </Grid>
      <Grid item xs={12} sm={6} md={3}>
        <StatCard
          title="Monthly Expenses"
          value={formatMoney(stats.monthlyExpenses)}
          icon={TrendingDownIcon}
          color="error"
        />
      </Grid>
      <Grid item xs={12} sm={6} md={3}>
        <StatCard
          title="Savings Rate"
          value={`${stats.savingsRate.toFixed(1)}%`}
          subtitle={stats.savingsRate >= 20 ? 'Great job!' : 'Try to save at least 20%'}
          icon={SavingsIcon}
          color="info"
        />
      </Grid>

      {/* Income Section */}
      <Grid item xs={12} lg={6}>
        <Card sx={{ height: '100%' }}>
          <CardHeader title="Income Overview" titleTypographyProps={{ variant: 'h6' }} />
          <CardContent>
            <Box height={300} mb={3}>
              {isLoading ? (
                <Skeleton variant="rectangular" height={300} />
              ) : (
                <Bar data={incomeChartData} options={chartOptions} />
              )}
            </Box>
            <Typography variant="subtitle2" gutterBottom>Recent Income</Typography>
            <RecentTransactionsTable data={incomeData?.recentIncome} type="income" />
          </CardContent>
        </Card>
      </Grid>

      {/* Expense Section */}
      <Grid item xs={12} lg={6}>
        <Card sx={{ height: '100%' }}>
          <CardHeader title="Expense Overview" titleTypographyProps={{ variant: 'h6' }} />
          <CardContent>
            <Box height={300} mb={3} display="flex" justifyContent="center">
              {isLoading ? (
                <Skeleton variant="circular" width={300} height={300} />
              ) : (
                <Doughnut data={expenseChartData} options={chartOptions} />
              )}
            </Box>
            <Typography variant="subtitle2" gutterBottom>Recent Expenses</Typography>
            <RecentTransactionsTable data={expenseData?.recentExpenses} type="expense" />
          </CardContent>
        </Card>
      </Grid>
    </Grid>
  );
};

DashboardOverview.propTypes = {
  incomeData: PropTypes.shape({ totalIncome: PropTypes.oneOfType([PropTypes.number, PropTypes.string]), totalMonthlyIncome: PropTypes.oneOfType([PropTypes.number, PropTypes.string]), recentIncome: PropTypes.arrayOf(PropTypes.object) }),
  expenseData: PropTypes.shape({ totalExpenses: PropTypes.oneOfType([PropTypes.number, PropTypes.string]), totalMonthlyExpenses: PropTypes.oneOfType([PropTypes.number, PropTypes.string]), recentExpenses: PropTypes.arrayOf(PropTypes.object) }),
  userData: PropTypes.shape({ accountBalance: PropTypes.oneOfType([PropTypes.number, PropTypes.string]) }),
  isLoading: PropTypes.bool,
};

export default DashboardOverview;