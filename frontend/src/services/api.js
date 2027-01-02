import { changesLedger, publishChange } from './ledgerEvents';
/**
 * Centralized API Service Layer
 * All API calls go through this service for consistency
 */

export const API_BASE_URL = (import.meta.env.VITE_API_URL || (import.meta.env.PROD ? '/api' : 'http://localhost:5000/api')).replace(/\/+$/, '');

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
    const headers = this.balanceGrant ? { 'X-Balance-Grant': this.balanceGrant } : {};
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
      const failure = new Error(error.error || error.message || `HTTP ${response.status}: ${response.statusText}`);
      failure.status = response.status;
      throw failure;
    }
    return response.json();
  }

  // Generic request methods
  async request(endpoint, options = {}) {
    const method = options.method || 'GET';
    const grant = this.balanceGrant;
    let response;
    try {
      response = await fetch(`${this.baseURL}${endpoint}`, {
        ...options,
        credentials: 'include',
        headers: { ...this.getHeaders(!(options.body instanceof FormData), method), ...options.headers },
      });
    } catch (error) {
      if (error instanceof TypeError) throw new TypeError(method === 'GET'
        ? 'Connection unavailable. Reconnect and try again.'
        : 'Connection lost. Check history before repeating this action.');
      throw error;
    }
    if (response.status === 423 && this.balanceGrant === grant) {
      this.balanceGrant = null;
      window.dispatchEvent(new Event('spendsmart:locked'));
    }
    if (response.ok && changesLedger(method, endpoint)) publishChange();
    return response;
  }

  // Preserve full option sets for forms and secondary lists. Main ledgers
  // use server-side filtering and request only their current result page.
  async collection(endpoint, key) {
    const separator = endpoint.includes('?') ? '&' : '?';
    const limit = 200;
    const rows = [];
    let first;
    for (let offset = 0; ; offset += limit) {
      const result = await this.get(endpoint + separator + new URLSearchParams({ limit, offset }));
      first ??= result;
      const batch = result[key];
      rows.push(...batch);
      if (batch.length < limit || result.pagination?.hasMore === false) break;
    }
    return { ...first, [key]: rows };
  }

  async download(endpoint, filename) {
    const response = await this.request(endpoint);
    if (!response.ok) return this.handleResponse(response);
    const file = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');
    link.href = file;
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(file), 1000);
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
    const result = await this.handleResponse(response);
    if (endpoint === '/schedules/process-due' && result.processed > 0) publishChange();
    return result;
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
    getAll: (params = {}) => {
      const query = new URLSearchParams(params).toString();
      return this.get(`/get-user-income${query ? `?${query}` : ''}`);
    },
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
    getAll: (params = {}) => {
      const query = new URLSearchParams(params).toString();
      return this.get(`/get-user-expenses${query ? `?${query}` : ''}`);
    },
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
    getAll: () => this.collection('/budgets?includeActuals=1', 'budgets'),
    add: (data) => this.post('/budgets', data),
    update: (id, data) => this.put(`/budgets/${id}`, data),
    delete: (id) => this.delete(`/budgets/${id}`),
    rollover: (id, data = {}) => this.post(`/budgets/${id}/rollover`, data),
    getAnalysis: () => this.post('/budget-analysis', {}),
  };

  // Saving Goals endpoints
  savingGoal = {
    getAll: () => this.collection('/saving-goals', 'saving_goals'),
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

  // Income allocation endpoints (Checkpoint 3.1)
  allocation = {
    templates: () => this.get('/allocation-templates'),
    addTemplate: (data) => this.post('/allocation-templates', data),
    updateTemplate: (id, data) => this.put(`/allocation-templates/${id}`, data),
    deleteTemplate: (id) => this.delete(`/allocation-templates/${id}`),
    list: () => this.get('/income-allocations'),
    preview: (data) => this.post('/income-allocations/preview', data),
    create: (data) => this.post('/income-allocations', data),
    update: (id, data) => this.put(`/income-allocations/${id}`, data),
    approve: (id) => this.post(`/income-allocations/${id}/approve`, {}),
    reject: (id) => this.post(`/income-allocations/${id}/reject`, {}),
    delete: (id) => this.delete(`/income-allocations/${id}`),
  };

  // Planned expenses + calendar (Checkpoint 3.5)
  planned = {
    list: (status = '') => this.get(`/planned-expenses${status ? `?status=${status}` : ''}`),
    add: (data) => this.post('/planned-expenses', data),
    update: (id, data) => this.put(`/planned-expenses/${id}`, data),
    confirm: (id) => this.post(`/planned-expenses/${id}/confirm`, {}),
    cancel: (id) => this.post(`/planned-expenses/${id}/cancel`, {}),
    delete: (id) => this.delete(`/planned-expenses/${id}`),
    calendar: (month, year) => this.get(`/calendar?month=${month}&year=${year}`),
  };

  // Analytics aggregates (Checkpoint 4.1)
  analytics = {
    get: (query) => this.get(`/analytics?${query}`),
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
