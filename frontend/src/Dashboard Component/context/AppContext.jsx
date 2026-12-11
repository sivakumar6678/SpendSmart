import PropTypes from 'prop-types';
import { useCallback, useState, useEffect } from 'react';
import { apiService } from '../../services/api';

import AppContext from './dashboardContext';

export const AppProvider = ({ children, features }) => {
  const [userData, setUserData] = useState(null);
  const [incomeData, setIncomeData] = useState(null);
  const [expenseData, setExpenseData] = useState(null);
  const [budgets, setBudgets] = useState([]);
  const [savingGoals, setSavingGoals] = useState([]);
  const [notifications, setNotifications] = useState([]);
  const [achievements, setAchievements] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [insights, setInsights] = useState([]);
  const [paymentMethodAnalysis, setPaymentMethodAnalysis] = useState(null);
  const [budgetAnalysis, setBudgetAnalysis] = useState([]);
  const [unreadNotifications, setUnreadNotifications] = useState(0);

  const token = localStorage.getItem('token');

  // Fetch user data
  const fetchUserData = useCallback(async () => {
    if (!token) return;
    
    try {
      const data = await apiService.user.getData();
      setUserData(data);
    } catch (error) {
      console.error('Error fetching user data:', error);
      setError('Failed to load user data');
    }
  }, [token]);

  // Fetch income and expense data
  const fetchFinancialData = useCallback(async () => {
    if (!token) return;
    
    try {
      const [income, expense] = await Promise.all([
        apiService.income.getAll(),
        apiService.expense.getAll()
      ]);
      setIncomeData(income);
      setExpenseData(expense);
    } catch (error) {
      console.error('Error fetching financial data:', error);
      setError('Failed to load financial data');
    }
  }, [token]);

  // Fetch budgets
  const fetchBudgets = useCallback(async () => {
    if (!token || features.budgets === false) return;
    
    try {
      const data = await apiService.budget.getAll();
      setBudgets(data.budgets);
    } catch (error) {
      console.error('Error fetching budgets:', error);
    }
  }, [token, features.budgets]);

  // Fetch saving goals
  const fetchSavingGoals = useCallback(async () => {
    if (!token || features.goals === false) return;
    
    try {
      const data = await apiService.savingGoal.getAll();
      setSavingGoals(data.saving_goals);
    } catch (error) {
      console.error('Error fetching saving goals:', error);
    }
  }, [token, features.goals]);

  // Fetch notifications
  const fetchNotifications = useCallback(async () => {
    if (!token) return;
    
    try {
      const data = await apiService.notification.getAll();
      setNotifications(data.notifications);
      
      // Count unread notifications
      const unread = data.unread_count;
      setUnreadNotifications(unread);
    } catch (error) {
      console.error('Error fetching notifications:', error);
    }
  }, [token]);

  // Fetch achievements
  const fetchAchievements = useCallback(async () => {
    if (!token || features.achievements === false) return;
    
    try {
      const data = await apiService.achievement.getAll();
      setAchievements(data.achievements);
    } catch (error) {
      console.error('Error fetching achievements:', error);
    }
  }, [token, features.achievements]);

  // Fetch financial insights
  const fetchInsights = useCallback(async () => {
    if (!token || features.insights === false) return;
    
    try {
      const data = await apiService.insight.getAll();
      setInsights(data.insights);
    } catch (error) {
      console.error('Error fetching insights:', error);
    }
  }, [token, features.insights]);

  // Fetch payment method analysis
  const fetchPaymentMethodAnalysis = useCallback(async () => {
    if (!token) return;
    
    try {
      const data = await apiService.insight.getPaymentMethodAnalysis();
      setPaymentMethodAnalysis(data.payment_method_analysis);
    } catch (error) {
      console.error('Error fetching payment method analysis:', error);
    }
  }, [token]);

  // Fetch budget analysis
  const fetchBudgetAnalysis = useCallback(async () => {
    if (!token || features.budgets === false) return;
    
    try {
      const data = await apiService.budget.getAnalysis();
      setBudgetAnalysis(data.budget_analysis);
    } catch (error) {
      console.error('Error fetching budget analysis:', error);
    }
  }, [token, features.budgets]);

  // Mark notifications as read
  const markNotificationsAsRead = async (notificationIds = []) => {
    if (!token) return;
    
    try {
      await apiService.notification.markAsRead(notificationIds);
      
      await fetchNotifications();
    } catch (error) {
      console.error('Error marking notifications as read:', error);
      setError('Could not mark notifications as read. Try again.');
    }
  };

  // Add a new budget
  const addBudget = async (budgetData) => {
    if (!token) return;
    
    try {
      const newBudget = await apiService.budget.add(budgetData);
      setBudgets(prevBudgets => [...prevBudgets, newBudget]);
      
      // Refresh budget analysis
      fetchBudgetAnalysis();
      
      return newBudget;
    } catch (error) {
      console.error('Error adding budget:', error);
      throw error;
    }
  };

  // Update a budget
  const updateBudget = async (budgetId, budgetData) => {
    if (!token) return;
    
    try {
      const updatedBudget = await apiService.budget.update(budgetId, budgetData);
      setBudgets(prevBudgets => 
        prevBudgets.map(budget => 
          budget.id === budgetId ? updatedBudget : budget
        )
      );
      
      // Refresh budget analysis
      fetchBudgetAnalysis();
      
      return updatedBudget;
    } catch (error) {
      console.error('Error updating budget:', error);
      throw error;
    }
  };

  // Delete a budget
  const deleteBudget = async (budgetId) => {
    if (!token) return;
    
    try {
      await apiService.budget.delete(budgetId);
      setBudgets(prevBudgets => 
        prevBudgets.filter(budget => budget.id !== budgetId)
      );
      
      // Refresh budget analysis
      fetchBudgetAnalysis();
    } catch (error) {
      console.error('Error deleting budget:', error);
      throw error;
    }
  };

  // Add a new saving goal
  const addSavingGoal = async (goalData) => {
    if (!token) return;
    
    try {
      const newGoal = await apiService.savingGoal.add(goalData);
      setSavingGoals(prevGoals => [...prevGoals, newGoal]);
      
      return newGoal;
    } catch (error) {
      console.error('Error adding saving goal:', error);
      throw error;
    }
  };

  // Update a saving goal
  const updateSavingGoal = async (goalId, goalData) => {
    if (!token) return;
    
    try {
      const updatedGoal = await apiService.savingGoal.update(goalId, goalData);
      setSavingGoals(prevGoals => 
        prevGoals.map(goal => 
          goal.id === goalId ? updatedGoal : goal
        )
      );
      
      return updatedGoal;
    } catch (error) {
      console.error('Error updating saving goal:', error);
      throw error;
    }
  };

  // Delete a saving goal
  const deleteSavingGoal = async (goalId) => {
    if (!token) return;
    
    try {
      await apiService.savingGoal.delete(goalId);
      setSavingGoals(prevGoals => 
        prevGoals.filter(goal => goal.id !== goalId)
      );
    } catch (error) {
      console.error('Error deleting saving goal:', error);
      throw error;
    }
  };

  const refreshData = async () => {
    setError(null);
    await Promise.all([
      fetchUserData(), fetchFinancialData(), fetchBudgets(), fetchSavingGoals(), fetchInsights(),
      fetchPaymentMethodAnalysis(), fetchBudgetAnalysis(), fetchAchievements()
    ]);
    await fetchNotifications();
  };

  // Update a transaction
  const updateTransaction = async (transactionId, transactionData) => {
    if (!token) return;
    
    try {
      const updatedTransaction = await apiService.expense.update(transactionId, transactionData);
      
      await refreshData();
      
      return updatedTransaction;
    } catch (error) {
      console.error('Error updating transaction:', error);
      throw error;
    }
  };

  // Delete a transaction
  const deleteTransaction = async (transactionId) => {
    if (!token) return;
    
    try {
      await apiService.expense.delete(transactionId);
      
      await refreshData();
    } catch (error) {
      console.error('Error deleting transaction:', error);
      throw error;
    }
  };

  // Update an income
  const updateIncome = async (incomeId, incomeData) => {
    if (!token) return;
    
    try {
      const updatedIncome = await apiService.income.update(incomeId, incomeData);
      
      await refreshData();
      
      return updatedIncome;
    } catch (error) {
      console.error('Error updating income:', error);
      throw error;
    }
  };

  // Delete an income
  const deleteIncome = async (incomeId) => {
    if (!token) return;
    
    try {
      await apiService.income.delete(incomeId);
      
      await refreshData();
    } catch (error) {
      console.error('Error deleting income:', error);
      throw error;
    }
  };

  // Filter transactions
  const filterTransactions = async (filters) => {
    if (!token) return;
    
    try {
      const data = await apiService.expense.filter(filters);
      return data.transactions;
    } catch (error) {
      console.error('Error filtering transactions:', error);
      throw error;
    }
  };

  // Filter incomes
  const filterIncomes = async (filters) => {
    if (!token) return;
    
    try {
      const data = await apiService.income.filter(filters);
      return data.incomes;
    } catch (error) {
      console.error('Error filtering incomes:', error);
      throw error;
    }
  };

  // Load all data on initial render
  useEffect(() => {
    const loadAllData = async () => {
      setLoading(true);
      try {
        await Promise.all([
          fetchUserData(),
          fetchFinancialData(),
          fetchBudgets(),
          fetchSavingGoals(),
          fetchAchievements(),
          fetchInsights(),
          fetchPaymentMethodAnalysis(),
          fetchBudgetAnalysis()
        ]);
        await fetchNotifications();
      } catch (error) {
        console.error('Error loading data:', error);
        setError('Failed to load data');
      } finally {
        setLoading(false);
      }
    };
    
    if (token) {
      loadAllData();
    } else {
      setLoading(false);
    }
  }, [token, fetchUserData, fetchFinancialData, fetchBudgets, fetchSavingGoals, fetchNotifications, fetchAchievements, fetchInsights, fetchPaymentMethodAnalysis, fetchBudgetAnalysis]);

  // Refresh notifications every minute
  useEffect(() => {
    if (!token) return;
    
    const interval = setInterval(() => {
      fetchNotifications();
    }, 60000);
    
    return () => clearInterval(interval);
  }, [token, fetchNotifications]);

  const value = {
    userData,
    incomeData,
    expenseData,
    budgets,
    savingGoals,
    notifications,
    achievements,
    insights,
    paymentMethodAnalysis,
    budgetAnalysis,
    unreadNotifications,
    loading,
    error,
    refreshData,
    fetchUserData,
    fetchFinancialData,
    fetchBudgets,
    fetchSavingGoals,
    fetchNotifications,
    fetchAchievements,
    fetchInsights,
    fetchPaymentMethodAnalysis,
    fetchBudgetAnalysis,
    markNotificationsAsRead,
    addBudget,
    updateBudget,
    deleteBudget,
    addSavingGoal,
    updateSavingGoal,
    deleteSavingGoal,
    updateTransaction,
    deleteTransaction,
    updateIncome,
    deleteIncome,
    filterTransactions,
    filterIncomes
  };

  return (
    <AppContext.Provider value={value}>
      {children}
    </AppContext.Provider>
  );
};

AppProvider.propTypes = {
  children: PropTypes.node.isRequired,
  features: PropTypes.object.isRequired,
};
