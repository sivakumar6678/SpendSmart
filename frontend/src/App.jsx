import { Routes, Route, Navigate } from 'react-router-dom';
import { lazy, Suspense, useEffect, useState } from 'react';
import { apiService } from './services/api';
import './App.css'
import HomeComponent from './Home Component';
import LoginComponent from './Login Component';
import LoadingIndicator from './Dashboard Component/components/common/LoadingIndicator';

import PinGate from './Dashboard Component/workspace/PinGate';
import { setQueueOwner } from './offlineQueue';

const Dashboard = lazy(() => import('./Dashboard Component/index.jsx'));

function ProtectedDashboard() {
  const [authenticated, setAuthenticated] = useState(null);
  useEffect(() => {
    let active = true;
    apiService.auth.session().then(session => {
      if (active) { setQueueOwner(session.userId); setAuthenticated(session); }
    })
      .catch(() => { if (active) setAuthenticated(false); });
    return () => { active = false; setQueueOwner(null); };
  }, []);

  if (authenticated === null) return <LoadingIndicator label="Checking session…" />;
  if (!authenticated) return <Navigate to="/login" replace />;

  return (
    <Suspense fallback={<LoadingIndicator label="Loading dashboard…" />}>
      <PinGate sessionId={authenticated.sessionId}>
        <Dashboard owner={authenticated.userId} />
      </PinGate>
    </Suspense>
  );
}

function App() {
  useEffect(() => { localStorage.removeItem('token'); }, []);
  return (
    <Routes>
      <Route path="/" element={<HomeComponent />} />
      <Route path="/login" element={<LoginComponent />} />
      <Route path="/dashboard/*" element={<ProtectedDashboard />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

export default App;
