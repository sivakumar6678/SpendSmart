import PropTypes from 'prop-types';
import { lazy, Suspense, useEffect, useState } from 'react';
import { NavLink, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { Alert, Badge, BottomNavigation, BottomNavigationAction, Button, Drawer, IconButton, Menu, MenuItem } from '@mui/material';
import {
  Add, AccountBalanceWalletOutlined, ArrowDownward, ArrowUpward, CategoryOutlined, DateRangeOutlined, EmojiEventsOutlined,
  FlagOutlined, InsightsOutlined, Logout, Menu as MenuIcon, MoreHoriz, NotificationsOutlined, PersonOutline,
  SchoolOutlined, PieChartOutline, ReceiptLongOutlined, SavingsOutlined, SpaceDashboardOutlined,
} from '@mui/icons-material';
import { AppProvider } from './context/AppContext';
import LoadingIndicator from './components/common/LoadingIndicator';
import { useAppContext } from './context/dashboardContext';
import IncomeForm from './Income';
import ExpenseForm from './Expense';
import ProfileSection from './components/ProfileSection';
import EditProfileSection from './components/EditProfileSection';
import LogoutSection from './components/LogoutSection';
const Tutorial = lazy(() => import('./workspace/Tutorial'));
const Schedules = lazy(() => import('./workspace/Schedules'));
const IncomeAllocation = lazy(() => import('./workspace/IncomeAllocation'));
const PlannedExpenses = lazy(() => import('./workspace/PlannedExpenses'));
const Analytics = lazy(() => import('./workspace/Analytics'));
const BudgetList = lazy(() => import('./components/Budget/BudgetList'));
const SavingGoalList = lazy(() => import('./components/SavingGoals/SavingGoalList'));
const AchievementsList = lazy(() => import('./components/Achievements/AchievementsList'));
const FinancialInsights = lazy(() => import('./components/Insights/FinancialInsights'));
import NotificationCenter from './components/Notifications/NotificationCenter';
import Overview from './workspace/Overview';
import OnboardingPrompt from './workspace/OnboardingPrompt';
import SyncStatus from './workspace/SyncStatus';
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
    ['allocation', 'Income allocation', SavingsOutlined],
    ['schedules', 'Recurring entries', ReceiptLongOutlined], ['budgets', 'Budgets', PieChartOutline], ['goals', 'Savings goals', SavingsOutlined],
    ['planned', 'Planned & calendar', DateRangeOutlined],
    ['reports', 'Reports', ReceiptLongOutlined], ['insights', 'Insights', InsightsOutlined],
    ['achievements', 'Achievements', EmojiEventsOutlined], ['analytics', 'Analytics', InsightsOutlined],
  ] },
  { label: 'Account', items: [
    ['tutorial', 'Tutorial', SchoolOutlined], ['notifications', 'Notifications', NotificationsOutlined], ['profile', 'Profile', PersonOutline], ['settings', 'Settings', MenuIcon], ['logout', 'Sign out', Logout],
  ] },
];

// Checkpoint 1D.1 mobile shortcuts (APPLICATION_FLOW §03 proposed):
// Dashboard, Transactions, Accounts, Planning, More. Planning opens the
// workspace drawer (full navigation); More opens it too. Desktop keeps
// the sidebar; the top-bar Add transaction stays reachable everywhere.
const mobileShortcuts = [
  ['', 'Dashboard', SpaceDashboardOutlined],
  ['history', 'Transactions', ReceiptLongOutlined],
  ['accounts', 'Accounts', AccountBalanceWalletOutlined],
  ['budgets', 'Planning', DateRangeOutlined],
];

function DashboardContent({ features, setFeatures }) {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const { userData, loading, error, unreadNotifications } = useAppContext();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [entryMenu, setEntryMenu] = useState(null);
  const [menuPath, setMenuPath] = useState('');
  const overview = pathname.replace(/\/$/, '') === '/dashboard';
  const mobileSection = mobileShortcuts.findIndex(([path]) =>
    path === '' ? overview : pathname.startsWith(`/dashboard/${path}`));
  useEffect(() => {
    const main = document.getElementById('main-content');
    if (main) {
      main.setAttribute('tabindex', '-1');
      main.focus({ preventScroll: true });
    }
  }, [pathname]);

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
    <span className="sr-only" role="status" aria-live="polite">{pathname === '/dashboard' ? 'Overview page' : `${pathname.split('/').filter(Boolean).pop()?.replace(/-/g, ' ') || 'Dashboard'} page`}</span>
    {/* SEO/A11y: skip-to-content link for keyboard users */}
    <a href="#main-content" className="spend-skip-link">Skip to main content</a>
    <aside className="ledger-sidebar">{nav}</aside>
    <Drawer open={mobileOpen} onClose={() => setMobileOpen(false)} PaperProps={{ className: 'ledger-mobile-nav' }}>{nav}</Drawer>
    <div className="ledger-main">
      <header className="ledger-topbar">
        <IconButton className="ledger-mobile-toggle" aria-label="Open navigation" onClick={() => setMobileOpen(true)}><MenuIcon /></IconButton>
        <span className="ledger-topbar-title"><FlagOutlined fontSize="small" /> Personal finances</span>
        <div className="ledger-topbar-actions">
          <IconButton component={NavLink} aria-label="Tutorial for this section" title="Tutorial for this section"
            to={pathname.endsWith('/tutorial') ? '/dashboard/tutorial' : '/dashboard/tutorial?topic=' + (pathname.split('/')[2] || 'overview')}>
            <SchoolOutlined />
          </IconButton>
          <IconButton component={NavLink} to="/dashboard/notifications" aria-label="Notifications">
            <Badge color="error" badgeContent={unreadNotifications}><NotificationsOutlined /></Badge>
          </IconButton>
          {overview && <Button variant="contained" startIcon={<Add />} aria-label="New transaction menu" onClick={event => { setEntryMenu(event.currentTarget); setMenuPath(pathname); }}>New transaction</Button>}
          <Menu anchorEl={entryMenu} open={Boolean(entryMenu) && menuPath === pathname} onClose={() => setEntryMenu(null)}>
            <MenuItem component={NavLink} to="/dashboard/income?new=1" onClick={() => setEntryMenu(null)}>Add income</MenuItem>
            <MenuItem component={NavLink} to="/dashboard/expenses?new=1" onClick={() => setEntryMenu(null)}>Add expense</MenuItem>
          </Menu>
        </div>
      </header>
      <main id="main-content" className="ledger-content">
        <SyncStatus />
        {/* AUDIT-R3 soft gate: prompt also surfaces on entry pages
            while the user has no account (dismissible, never blocking). */}
        {(overview || pathname.startsWith('/dashboard/history') || pathname.startsWith('/dashboard/income') || pathname.startsWith('/dashboard/expenses')) && <OnboardingPrompt />}
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        <Suspense fallback={<LoadingIndicator label="Loading page" />}><Routes>
          <Route index element={<Overview />} />
          <Route path="tutorial" element={<Tutorial features={features} />} />
          <Route path="settings" element={<Features features={features} onChange={setFeatures} />} />
          <Route path="accounts" element={<Accounts />} />
          <Route path="history" element={<History />} />
          <Route path="income" element={<IncomeForm />} />
          <Route path="expenses" element={<ExpenseForm />} />
          <Route path="categories" element={features.categories ? <Overview key="categories" view="categories" /> : <Navigate replace to="/dashboard/settings" />} />
          <Route path="allocation" element={features.allocation ? <IncomeAllocation /> : <Navigate replace to="/dashboard/settings" />} />
          <Route path="planned" element={features.planned ? <PlannedExpenses /> : <Navigate replace to="/dashboard/settings" />} />
          <Route path="schedules" element={features.schedules ? <Schedules /> : <Navigate replace to="/dashboard/settings" />} />
          <Route path="budgets" element={features.budgets ? <BudgetList /> : <Navigate replace to="/dashboard/settings" />} />
          <Route path="goals" element={features.goals ? <SavingGoalList /> : <Navigate replace to="/dashboard/settings" />} />
          <Route path="reports" element={features.reports ? <Overview key="report" view="report" /> : <Navigate replace to="/dashboard/settings" />} />
          <Route path="insights" element={features.insights ? <FinancialInsights /> : <Navigate replace to="/dashboard/settings" />} />
          <Route path="achievements" element={features.achievements ? <AchievementsList /> : <Navigate replace to="/dashboard/settings" />} />
          <Route path="analytics" element={features.analytics ? <Analytics /> : <Navigate replace to="/dashboard/settings" />} />
          <Route path="notifications" element={<NotificationCenter />} />
          <Route path="profile" element={userData ? <ProfileSection userData={userData} onEditProfile={() => navigate('/dashboard/profile/edit')} /> : loading ? <LoadingIndicator /> : null} />
          <Route path="profile/edit" element={userData ? <EditProfileSection userData={userData} onUpdateProfile={async () => { navigate('/dashboard/profile', { replace: true }); }} onCancel={() => navigate('/dashboard/profile')} /> : loading ? <LoadingIndicator /> : null} />
          <Route path="logout" element={<LogoutSection onCancel={() => navigate('/dashboard')} />} />
          <Route path="*" element={<Navigate replace to="/dashboard" />} />
        </Routes></Suspense>
      </main>
      <BottomNavigation className="ledger-bottom-nav" aria-label="Primary"
        value={mobileSection >= 0 ? mobileSection : 4}
        onChange={(_event, value) => {
          if (value === 3 || value === 4) { setMobileOpen(true); return; }
          const [path] = mobileShortcuts[value];
          navigate(path ? `/dashboard/${path}` : '/dashboard');
        }}>
        {mobileShortcuts.map(([, label, Icon]) =>
          <BottomNavigationAction key={label} label={label} icon={<Icon />} />)}
        <BottomNavigationAction label="More" icon={<MoreHoriz />} />
      </BottomNavigation>
    </div>
  </div>;
}

DashboardContent.propTypes = { features: PropTypes.object.isRequired, setFeatures: PropTypes.func.isRequired };

export default function Dashboard({ owner }) {
  const [features, setFeatures] = useState(readFeatures);
  return <AppProvider owner={owner} features={features}><DashboardContent features={features} setFeatures={setFeatures} /></AppProvider>;
}

Dashboard.propTypes = { owner: PropTypes.string.isRequired };
