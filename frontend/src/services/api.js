/**
 * Centralized API Service Layer
 * All API calls go through this service for consistency
 */

export const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://127.0.0.1:5000/api';

export const profileImageUrl = (path) => path
  ? new URL(path, new URL(API_BASE_URL, window.location.origin).origin).href
  : undefined;

class ApiService {
  constructor() {
    this.baseURL = API_BASE_URL;
  }

  getToken() {
    return localStorage.getItem('token');
  }

  getHeaders(includeContentType = true) {
    const headers = {};
    const token = this.getToken();

    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }

    if (includeContentType) {
      headers['Content-Type'] = 'application/json';
    }

    return headers;
  }

  async handleResponse(response) {
    if (response.status === 401 && window.location.pathname.startsWith('/dashboard') && this.getToken()) {
      localStorage.removeItem('token');
      window.location.replace('/login');
    }
    if (!response.ok) {
      const error = await response.json().catch(() => ({ error: 'Unknown error occurred' }));
      throw new Error(error.error || error.message || `HTTP ${response.status}: ${response.statusText}`);
    }
    return response.json();
  }

  // Generic request methods
  async get(endpoint) {
    const response = await fetch(`${this.baseURL}${endpoint}`, {
      method: 'GET',
      headers: this.getHeaders(),
    });
    return this.handleResponse(response);
  }

  async post(endpoint, data) {
    const response = await fetch(`${this.baseURL}${endpoint}`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    });
    return this.handleResponse(response);
  }

  async put(endpoint, data) {
    const response = await fetch(`${this.baseURL}${endpoint}`, {
      method: 'PUT',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    });
    return this.handleResponse(response);
  }

  async delete(endpoint) {
    const response = await fetch(`${this.baseURL}${endpoint}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    });
    return this.handleResponse(response);
  }

  async postFormData(endpoint, formData) {
    const headers = {};
    const token = this.getToken();
    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }

    const response = await fetch(`${this.baseURL}${endpoint}`, {
      method: 'POST',
      headers,
      body: formData,
    });
    return this.handleResponse(response);
  }

  // Auth endpoints
  auth = {
    login: (email, password) => this.post('/login', { email, password }),
    signup: (data) => this.post('/signup', data),
    resetPassword: (data) => this.post('/reset-password', data),
  };

  // User endpoints
  user = {
    getData: () => this.get('/user-data'),
    updateProfile: (formData) => this.postFormData('/update-profile', formData),
  };

  // Income endpoints
  income = {
    getAll: () => this.get('/get-user-income'),
    add: (data) => this.post('/add-income', data),
    update: (id, data) => this.put(`/incomes/${id}`, data),
    delete: (id) => this.delete(`/incomes/${id}`),
    filter: (filters) => {
      const queryParams = new URLSearchParams();
      Object.entries(filters).forEach(([key, value]) => {
        if (value) queryParams.append(key, value);
      });
      return this.get(`/incomes/filter?${queryParams}`);
    },
  };

  // Expense/Transaction endpoints
  expense = {
    getAll: () => this.get('/get-user-expenses'),
    add: (data) => this.post('/add-expense', data),
    update: (id, data) => this.put(`/transactions/${id}`, data),
    delete: (id) => this.delete(`/transactions/${id}`),
    filter: (filters) => {
      const queryParams = new URLSearchParams();
      Object.entries(filters).forEach(([key, value]) => {
        if (value) queryParams.append(key, value);
      });
      return this.get(`/transactions/filter?${queryParams}`);
    },
  };

  // Budget endpoints
  budget = {
    getAll: () => this.get('/budgets'),
    add: (data) => this.post('/budgets', data),
    update: (id, data) => this.put(`/budgets/${id}`, data),
    delete: (id) => this.delete(`/budgets/${id}`),
    getAnalysis: () => this.post('/budget-analysis', {}),
  };

  // Saving Goals endpoints
  savingGoal = {
    getAll: () => this.get('/saving-goals'),
    add: (data) => this.post('/saving-goals', data),
    update: (id, data) => this.put(`/saving-goals/${id}`, data),
    delete: (id) => this.delete(`/saving-goals/${id}`),
  };

  // Notifications endpoints
  notification = {
    getAll: () => this.get('/notifications'),
    markAsRead: (ids = []) => this.post('/notifications/mark-read', { notification_ids: ids }),
  };

  // Achievements endpoints
  achievement = {
    getAll: () => this.post('/achievements', {}),
  };

  // Insights endpoints
  insight = {
    getAll: () => this.get('/financial-insights'),
    getPaymentMethodAnalysis: () => this.get('/payment-method-analysis'),
  };
}

// Export singleton instance
export const apiService = new ApiService();

export default apiService;
