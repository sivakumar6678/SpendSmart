/**
 * Centralized API Service Layer
 * All API calls go through this service for consistency
 */

export const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:5000/api';

export const profileImageUrl = (path) => path
  ? new URL(path, new URL(API_BASE_URL, window.location.origin).origin).href
  : undefined;

class ApiService {
  constructor() {
    this.baseURL = API_BASE_URL;
  }

  getCsrfToken() {
    const cookie = document.cookie.split('; ').find(part => part.startsWith('spendsmart_csrf='));
    return cookie ? decodeURIComponent(cookie.split('=').slice(1).join('=')) : null;
  }

  getHeaders(includeContentType = true, method = 'GET') {
    const headers = {};
    if (!['GET', 'HEAD', 'OPTIONS'].includes(method.toUpperCase())) {
      const csrf = this.getCsrfToken();
      if (csrf) headers['X-CSRF-TOKEN'] = csrf;
    }

    if (includeContentType) {
      headers['Content-Type'] = 'application/json';
    }

    return headers;
  }

  async handleResponse(response) {
    if (response.status === 401 && window.location.pathname.startsWith('/dashboard')) {
      window.location.replace('/login');
    }
    if (!response.ok) {
      const error = await response.json().catch(() => ({ error: 'Unknown error occurred' }));
      throw new Error(error.error || error.message || `HTTP ${response.status}: ${response.statusText}`);
    }
    return response.json();
  }

  // Generic request methods
  request(endpoint, options = {}) {
    const method = options.method || 'GET';
    return fetch(`${this.baseURL}${endpoint}`, {
      ...options,
      credentials: 'include',
      headers: { ...this.getHeaders(!(options.body instanceof FormData), method), ...options.headers },
    });
  }

  async get(endpoint) {
    const response = await this.request(endpoint);
    return this.handleResponse(response);
  }

  async post(endpoint, data) {
    const response = await this.request(endpoint, {
      method: 'POST',
      body: JSON.stringify(data),
    });
    return this.handleResponse(response);
  }

  async put(endpoint, data) {
    const response = await this.request(endpoint, {
      method: 'PUT',
      body: JSON.stringify(data),
    });
    return this.handleResponse(response);
  }

  async delete(endpoint) {
    const response = await this.request(endpoint, { method: 'DELETE' });
    return this.handleResponse(response);
  }

  async postFormData(endpoint, formData) {
    const response = await this.request(endpoint, {
      method: 'POST',
      body: formData,
    });
    return this.handleResponse(response);
  }

  // Auth endpoints
  auth = {
    login: (email, password) => this.post('/login', { email, password }),
    signup: (data) => this.post('/signup', data),
    resetPassword: (data) => this.post('/reset-password', data),
    session: () => this.get('/session'),
    logout: () => this.post('/logout', {}),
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
