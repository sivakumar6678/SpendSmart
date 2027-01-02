import { Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { lazy, Suspense, useEffect, useState } from 'react';
import { apiService } from './services/api';
import './App.css'
import HomeComponent from './Home Component';
import LoginComponent from './Login Component';
import LoadingIndicator from './Dashboard Component/components/common/LoadingIndicator';

import PinGate from './Dashboard Component/workspace/PinGate';
import { setQueueOwner } from './offlineQueue';
import SEO from './components/SEO';

const Dashboard = lazy(() => import('./Dashboard Component/index.jsx'));

function ProtectedDashboard() {
  const [authenticated, setAuthenticated] = useState(null);
  useEffect(() => {
    let active = true;
    apiService.auth.session().then(session => {
      if (active) { setQueueOwner(session.userId); setAuthenticated(session); }
    })
      .catch(error => { if (active) setAuthenticated(error.status === 401 ? false : 'unavailable'); });
    return () => { active = false; setQueueOwner(null); };
  }, []);

  if (authenticated === null) return <LoadingIndicator label="Checking session…" />;
  if (authenticated === 'unavailable') return <main className="ledger-panel" style={{ maxWidth: 480, margin: '15vh auto', padding: 28 }}>
    <h1>SpendSmart</h1><h2>Connection unavailable</h2>
    <p>Reconnect to verify your session and load your balances. Pending entries remain on this device.</p>
    <button type="button" onClick={() => window.location.reload()}>Try again</button>
  </main>;
  if (!authenticated) return <Navigate to="/login" replace />;

  return (
    <Suspense fallback={<LoadingIndicator label="Loading dashboard…" />}>
      <PinGate sessionId={authenticated.sessionId}>
        <Dashboard owner={authenticated.userId} />
      </PinGate>
    </Suspense>
  );
}

function RouteMetadata() {
  const { pathname } = useLocation();
  useEffect(() => {
    if (pathname === '/') document.title = 'SpendSmart — Personal Finance, Budgeting and Savings';
    else if (pathname === '/login') document.title = 'Sign in | SpendSmart';
    else {
      const page = pathname.split('/').filter(Boolean).pop() || 'Overview';
      const label = page.replace(/-/g, ' ').replace(/\b\w/g, character => character.toUpperCase());
      document.title = `${label} | SpendSmart`;
    }
    if (pathname === '/login') {
      const main = document.getElementById('main-content');
      if (main) {
        main.setAttribute('tabindex', '-1');
        main.focus({ preventScroll: true });
      }
    }
  }, [pathname]);

  const publicRoute = pathname === '/';
  const routeTitle = pathname === '/'
    ? 'SpendSmart — Personal Finance, Budgeting and Savings'
    : pathname === '/login'
      ? 'Sign in | SpendSmart'
      : 'Private workspace | SpendSmart';
  return <SEO title={routeTitle} index={publicRoute} />;
}

function App() {
  useEffect(() => { localStorage.removeItem('token'); }, []);
  return (
    <>
    <RouteMetadata />
    <Routes>
      <Route path="/" element={<HomeComponent />} />
      <Route path="/login" element={<LoginComponent />} />
      <Route path="/dashboard/*" element={<ProtectedDashboard />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
    </>
  )
}

export default App;
