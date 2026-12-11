import { Routes, Route, Navigate } from 'react-router-dom';
import { lazy, Suspense, useEffect, useState } from 'react';
import { apiService } from './services/api';
import './App.css'
import HomeComponent from './Home Component';
import LoginComponent from './Login Component';

const Dashboard = lazy(() => import('./Dashboard Component/index.jsx'));

function ProtectedDashboard() {
  const [authenticated, setAuthenticated] = useState(null);
  useEffect(() => {
    let active = true;
    apiService.auth.session().then(() => { if (active) setAuthenticated(true); })
      .catch(() => { if (active) setAuthenticated(false); });
    return () => { active = false; };
  }, []);

  if (authenticated === null) return <p role="status">Checking session…</p>;
  if (!authenticated) return <Navigate to="/login" replace />;

  return (
    <Suspense fallback={<p role="status">Loading dashboard…</p>}>
      <Dashboard />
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
