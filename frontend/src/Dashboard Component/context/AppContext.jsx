import PropTypes from 'prop-types';
import { useCallback, useState, useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import { apiService } from '../../services/api';
import { subscribeToChanges } from '../../services/ledgerEvents';
import AppContext from './dashboardContext';

const actions = {
  addBudget: apiService.budget.add,
  updateBudget: apiService.budget.update,
  deleteBudget: apiService.budget.delete,
  rolloverBudget: (id, amount) => apiService.budget.rollover(id, amount ? { amount: String(amount) } : {}),
  addSavingGoal: apiService.savingGoal.add,
  updateSavingGoal: apiService.savingGoal.update,
  deleteSavingGoal: apiService.savingGoal.delete,
  updateTransaction: apiService.expense.update,
  deleteTransaction: apiService.expense.delete,
  updateIncome: apiService.income.update,
  deleteIncome: apiService.income.delete,
};

export const AppProvider = ({ children, features, owner }) => {
  const { pathname } = useLocation();
  const [revision, setRevision] = useState(0);
  const refreshData = useCallback(() => setRevision(n => n + 1), []);
  const [data, setData] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [alerts, setAlerts] = useState({ notifications: [], unread_count: 0 });
  const [alertVersion, setAlertVersion] = useState(0);
  const [alertError, setAlertError] = useState('');
  const inbox = pathname.endsWith('/notifications');

  useEffect(() => subscribeToChanges(owner, refreshData), [owner, refreshData]);

  // Publish one snapshot per refresh. Ignore older responses even when
  // a second write finishes before the previous refresh returns.
  useEffect(() => {
    let active = true;
    const requests = {
      userData: apiService.user.getData(),
      wallet: apiService.get('/accounts'),
      ...(features.budgets && { budgets: apiService.budget.getAll().then(r => r.budgets),
        budgetAnalysis: apiService.budget.getAnalysis().then(r => r.budget_analysis) }),
      ...(features.goals && { savingGoals: apiService.savingGoal.getAll().then(r => r.saving_goals) }),
      ...(features.insights && { insights: apiService.insight.getAll().then(r => r.insights) }),
      ...(features.achievements && { achievements: apiService.achievement.getAll().then(r => r.achievements) }),
    };
    Promise.allSettled(Object.values(requests)).then(results => {
      if (!active) return;
      const snapshot = {};
      const failed = [];
      Object.keys(requests).forEach((key, index) => {
        const result = results[index];
        if (result.status === 'fulfilled') snapshot[key] = result.value;
        else failed.push(key);
      });
      setData(old => ({ ...old, ...snapshot }));
      setError(failed.length ? 'Some figures may be out of date. Refresh failed for ' + failed.join(', ') + '.' : '');
      setLoading(false);
      setAlertVersion(n => n + 1);
    });
    return () => { active = false; };
  }, [features, revision]);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const result = inbox ? await apiService.collection('/notifications', 'notifications')
          : await apiService.get('/notifications?limit=1');
        if (active) { setAlerts(result); setAlertError(''); }
      } catch (err) { if (active) setAlertError(err.message); }
    };
    load();
    const timer = setInterval(load, 60000);
    return () => { active = false; clearInterval(timer); };
  }, [inbox, alertVersion]);

  const markNotificationsAsRead = async ids => {
    try {
      await apiService.notification.markAsRead(ids);
      setAlertVersion(n => n + 1);
    } catch (err) { setAlertError(err.message); }
  };

  const value = {
    userData: null, wallet: null, budgets: [], savingGoals: [], insights: [], achievements: [],
    ...data, ...actions, owner, loading, error: error || alertError, refreshData, revision,
    notifications: alerts.notifications, unreadNotifications: alerts.unread_count,
    markNotificationsAsRead,
  };
  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
};

AppProvider.propTypes = {
  children: PropTypes.node.isRequired,
  owner: PropTypes.string.isRequired,
  features: PropTypes.object.isRequired,
};
