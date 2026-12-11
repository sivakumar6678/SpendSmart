import { Routes, Route, Navigate } from 'react-router-dom';
import { lazy, Suspense } from 'react';
import './App.css'
import HomeComponent from './Home Component';
import LoginComponent from './Login Component';

const Dashboard = lazy(() => import('./Dashboard Component/index.jsx'));

function ProtectedDashboard() {
  if (!localStorage.getItem('token')) {
    return <Navigate to="/login" replace />;
  }

  return (
    <Suspense fallback={<p role="status">Loading dashboard…</p>}>
      <Dashboard />
    </Suspense>
  );
}

function App() {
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
