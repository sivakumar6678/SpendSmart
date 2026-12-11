import PropTypes from 'prop-types';
import { lazy, Suspense, useState } from 'react';
import { NavLink, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { Alert, Badge, Button, CircularProgress, Drawer, IconButton, Menu, MenuItem } from '@mui/material';
import {
  Add, AccountBalanceWalletOutlined, ArrowDownward, ArrowUpward, CategoryOutlined, EmojiEventsOutlined,
  FlagOutlined, InsightsOutlined, Logout, Menu as MenuIcon, NotificationsOutlined, PersonOutline,
  PieChartOutline, ReceiptLongOutlined, SavingsOutlined, SpaceDashboardOutlined,
} from '@mui/icons-material';
import { AppProvider } from './context/AppContext';
import { useAppContext } from './context/dashboardContext';
import IncomeForm from './Income';
import ExpenseForm from './Expense';
import ProfileSection from './components/ProfileSection';
import EditProfileSection from './components/EditProfileSection';
import LogoutSection from './components/LogoutSection';
const Schedules = lazy(() => import('./workspace/Schedules'));
const BudgetList = lazy(() => import('./components/Budget/BudgetList'));
const SavingGoalList = lazy(() => import('./components/SavingGoals/SavingGoalList'));
const AchievementsList = lazy(() => import('./components/Achievements/AchievementsList'));
const FinancialInsights = lazy(() => import('./components/Insights/FinancialInsights'));
import NotificationCenter from './components/Notifications/NotificationCenter';
import Overview from './workspace/Overview';
import Accounts from './workspace/Accounts';
import Features from './workspace/Features';
import { readFeatures } from './workspace/featurePreferences';
import History from './workspace/History';
import Brand from '../Brand';
import './Dashboard.css';

const groups = [
  { label: 'Workspace', items: [
    ['', 'Overview', SpaceDashboardOutlined], ['accounts', 'Accounts', AccountBalanceWalletOutlined],
    ['history', 'Transactions', ReceiptLongOutlined],
    ['income', 'Income', ArrowDownward], ['expenses', 'Expenses', ArrowUpward], ['categories', 'Categories', CategoryOutlined],
  ] },
  { label: 'Planning', items: [
    ['schedules', 'Recurring entries', ReceiptLongOutlined], ['budgets', 'Budgets', PieChartOutline], ['goals', 'Savings goals', SavingsOutlined],
    ['reports', 'Reports', ReceiptLongOutlined], ['insights', 'Insights', InsightsOutlined],
    ['achievements', 'Achievements', EmojiEventsOutlined],
  ] },
  { label: 'Account', items: [
    ['notifications', 'Notifications', NotificationsOutlined], ['profile', 'Profile', PersonOutline], ['settings', 'Settings', MenuIcon], ['logout', 'Sign out', Logout],
  ] },
];

function DashboardContent({ features, setFeatures }) {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const { userData, loading, error, unreadNotifications, refreshData } = useAppContext();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [entryMenu, setEntryMenu] = useState(null);
  const [menuPath, setMenuPath] = useState('');
  const overview = pathname.replace(/\/$/, '') === '/dashboard';
  const nav = <nav aria-label="SpendSmart workspace" className="ledger-navigation">
    <Brand to="/dashboard" onClick={() => setMobileOpen(false)} />
    {groups.map(group => <div key={group.label} className="ledger-nav-group">
      <p>{group.label}</p>
      {group.items.filter(([path]) => features[path] !== false).map(([path, label, Icon]) => <NavLink key={label} end={!path}
        to={path ? `/dashboard/${path}` : '/dashboard'} onClick={() => setMobileOpen(false)}>
        <Icon fontSize="small" /><span>{label}</span>
        {path === 'notifications' && unreadNotifications > 0 && <small>{Math.min(unreadNotifications, 99)}</small>}
      </NavLink>)}
    </div>)}
  </nav>;

  return <div className="ledger-shell">
    <aside className="ledger-sidebar">{nav}</aside>
    <Drawer open={mobileOpen} onClose={() => setMobileOpen(false)} PaperProps={{ className: 'ledger-mobile-nav' }}>{nav}</Drawer>
    <div className="ledger-main">
      <header className="ledger-topbar">
        <IconButton className="ledger-mobile-toggle" aria-label="Open navigation" onClick={() => setMobileOpen(true)}><MenuIcon /></IconButton>
        <span className="ledger-topbar-title"><FlagOutlined fontSize="small" /> Personal finances</span>
        <div className="ledger-topbar-actions">
          <IconButton component={NavLink} to="/dashboard/notifications" aria-label="Notifications">
            <Badge color="error" badgeContent={unreadNotifications}><NotificationsOutlined /></Badge>
          </IconButton>
          {overview && <Button variant="contained" startIcon={<Add />} onClick={event => { setEntryMenu(event.currentTarget); setMenuPath(pathname); }}>New transaction</Button>}
          <Menu anchorEl={entryMenu} open={Boolean(entryMenu) && menuPath === pathname} onClose={() => setEntryMenu(null)}>
            <MenuItem component={NavLink} to="/dashboard/income?new=1" onClick={() => setEntryMenu(null)}>Add income</MenuItem>
            <MenuItem component={NavLink} to="/dashboard/expenses?new=1" onClick={() => setEntryMenu(null)}>Add expense</MenuItem>
          </Menu>
        </div>
      </header>
      <main className="ledger-content">
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        <Suspense fallback={<CircularProgress aria-label="Loading page" />}><Routes>
          <Route index element={<Overview />} />
          <Route path="settings" element={<Features features={features} onChange={setFeatures} />} />
          <Route path="accounts" element={<Accounts />} />
          <Route path="history" element={<History />} />
          <Route path="income" element={<IncomeForm onSuccess={refreshData} />} />
          <Route path="expenses" element={<ExpenseForm onSuccess={refreshData} />} />
          <Route path="categories" element={features.categories ? <Overview key="categories" view="categories" /> : <Navigate replace to="/dashboard/settings" />} />
          <Route path="schedules" element={features.schedules ? <Schedules /> : <Navigate replace to="/dashboard/settings" />} />
          <Route path="budgets" element={features.budgets ? <BudgetList /> : <Navigate replace to="/dashboard/settings" />} />
          <Route path="goals" element={features.goals ? <SavingGoalList /> : <Navigate replace to="/dashboard/settings" />} />
          <Route path="reports" element={features.reports ? <Overview key="report" view="report" /> : <Navigate replace to="/dashboard/settings" />} />
          <Route path="insights" element={features.insights ? <FinancialInsights /> : <Navigate replace to="/dashboard/settings" />} />
          <Route path="achievements" element={features.achievements ? <AchievementsList /> : <Navigate replace to="/dashboard/settings" />} />
          <Route path="notifications" element={<NotificationCenter />} />
          <Route path="profile" element={userData ? <ProfileSection userData={userData} onEditProfile={() => navigate('/dashboard/profile/edit')} /> : loading ? <CircularProgress /> : null} />
          <Route path="profile/edit" element={userData ? <EditProfileSection userData={userData} onUpdateProfile={async () => { await refreshData(); navigate('/dashboard/profile', { replace: true }); }} onCancel={() => navigate('/dashboard/profile')} /> : loading ? <CircularProgress /> : null} />
          <Route path="logout" element={<LogoutSection onCancel={() => navigate('/dashboard')} />} />
          <Route path="*" element={<Navigate replace to="/dashboard" />} />
        </Routes></Suspense>
      </main>
    </div>
  </div>;
}

DashboardContent.propTypes = { features: PropTypes.object.isRequired, setFeatures: PropTypes.func.isRequired };

export default function Dashboard() {
  const [features, setFeatures] = useState(readFeatures);
  return <AppProvider features={features}><DashboardContent features={features} setFeatures={setFeatures} /></AppProvider>;
}
