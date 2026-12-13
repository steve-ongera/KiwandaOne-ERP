/**
 * KiwandaOne ERP — API service
 * Axios instance with JWT access/refresh handling, branch scoping and every backend endpoint.
 */
import axios from 'axios'

export const API_URL = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000/api'

const ACCESS_KEY = 'kiwanda_access'
const REFRESH_KEY = 'kiwanda_refresh'
const USER_KEY = 'kiwanda_user'
const BRANCH_KEY = 'kiwanda_branch'

// ── Token & session helpers ────────────────────────────────
export const tokens = {
  get access() { return localStorage.getItem(ACCESS_KEY) },
  get refresh() { return localStorage.getItem(REFRESH_KEY) },
  set({ access, refresh }) {
    if (access) localStorage.setItem(ACCESS_KEY, access)
    if (refresh) localStorage.setItem(REFRESH_KEY, refresh)
  },
  clear() {
    ;[ACCESS_KEY, REFRESH_KEY, USER_KEY].forEach((k) => localStorage.removeItem(k))
  },
}

export const session = {
  getUser() {
    try { return JSON.parse(localStorage.getItem(USER_KEY)) } catch { return null }
  },
  setUser(user) { localStorage.setItem(USER_KEY, JSON.stringify(user)) },
  // Admin / GM can view any branch; '' means all branches
  getBranch() { return localStorage.getItem(BRANCH_KEY) || '' },
  setBranch(id) { id ? localStorage.setItem(BRANCH_KEY, id) : localStorage.removeItem(BRANCH_KEY) },
}

// ── Axios instance ─────────────────────────────────────────
const api = axios.create({ baseURL: API_URL, headers: { 'Content-Type': 'application/json' }, timeout: 30000 })

api.interceptors.request.use((config) => {
  const token = tokens.access
  if (token) config.headers.Authorization = `Bearer ${token}`
  // Apply the selected branch to reads unless the caller set one explicitly
  const branch = session.getBranch()
  if (branch && (config.method || 'get') === 'get') {
    config.params = { ...(config.params || {}) }
    if (!('branch' in config.params)) config.params.branch = branch
  }
  return config
})

let refreshing = null
api.interceptors.response.use(
  (res) => res,
  async (error) => {
    const original = error.config
    const status = error.response?.status
    const isAuthCall = original?.url?.includes('/auth/login') || original?.url?.includes('/auth/refresh')
    if (status === 401 && !original._retry && !isAuthCall && tokens.refresh) {
      original._retry = true
      try {
        refreshing = refreshing || axios.post(`${API_URL}/auth/refresh/`, { refresh: tokens.refresh })
        const { data } = await refreshing
        tokens.set(data)
        original.headers.Authorization = `Bearer ${data.access}`
        return api(original)
      } catch (e) {
        tokens.clear()
        window.location.href = '/login'
        return Promise.reject(e)
      } finally {
        refreshing = null
      }
    }
    return Promise.reject(error)
  }
)

// ── Helpers ────────────────────────────────────────────────
/** Unwrap DRF paginated responses ({results: [...]}) or plain arrays into an array. */
export const normalizeList = (data) => {
  if (Array.isArray(data)) return data
  if (data && Array.isArray(data.results)) return data.results
  return []
}

/** Turn any API error into one readable sentence. */
export const errorMessage = (err, fallback = 'Something went wrong. Try again.') => {
  const data = err?.response?.data
  if (!err?.response) return 'Cannot reach the server. Check your connection.'
  if (typeof data === 'string') return fallback
  if (data?.detail) return data.detail
  if (data && typeof data === 'object') {
    const [field, msgs] = Object.entries(data)[0] || []
    const msg = Array.isArray(msgs) ? msgs[0] : typeof msgs === 'object' ? JSON.stringify(msgs) : msgs
    return field === 'non_field_errors' ? msg : `${field.replace(/_/g, ' ')}: ${msg}`
  }
  return fallback
}

export const formatKES = (n) =>
  `KES ${Number(n || 0).toLocaleString('en-KE', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`

export const formatNumber = (n, digits = 0) =>
  Number(n || 0).toLocaleString('en-KE', { minimumFractionDigits: digits, maximumFractionDigits: digits })

const get = (url, params) => api.get(url, { params }).then((r) => r.data)
const post = (url, body = {}) => api.post(url, body).then((r) => r.data)

/** Standard CRUD for a DRF ModelViewSet. */
const crud = (base) => ({
  list: (params) => get(`${base}/`, params),
  all: (params) => get(`${base}/`, { page_size: 1000, ...params }).then(normalizeList),
  get: (id) => get(`${base}/${id}/`),
  create: (body) => post(`${base}/`, body),
  update: (id, body) => api.put(`${base}/${id}/`, body).then((r) => r.data),
  patch: (id, body) => api.patch(`${base}/${id}/`, body).then((r) => r.data),
  remove: (id) => api.delete(`${base}/${id}/`).then((r) => r.data),
})

/** Detail action: POST /base/{id}/{name}/ */
const act = (base, name) => (id, body) => post(`${base}/${id}/${name}/`, body)

// ── Auth ───────────────────────────────────────────────────
export const authAPI = {
  login: async (username, password) => {
    const data = await post('/auth/login/', { username, password })
    tokens.set(data)
    session.setUser(data.user)
    return data.user
  },
  logout: () => { tokens.clear(); session.setBranch('') },
  me: () => get('/auth/me/'),
  updateMe: (body) => api.patch('/auth/me/', body).then((r) => r.data),
  changePassword: (old_password, new_password) => post('/auth/change-password/', { old_password, new_password }),
}

// ── Administration ─────────────────────────────────────────
export const usersAPI = {
  ...crud('/users'),
  roles: () => get('/users/roles/'),
  resetPassword: (id, password) => post(`/users/${id}/reset_password/`, { password }),
}
export const branchesAPI = crud('/branches')
export const auditLogsAPI = { list: (p) => get('/audit-logs/', p), get: (id) => get(`/audit-logs/${id}/`) }
export const notificationsAPI = {
  list: (p) => get('/notifications/', p),
  unreadCount: () => get('/notifications/unread_count/'),
  markRead: (id) => post(`/notifications/${id}/mark_read/`),
  markAllRead: () => post('/notifications/mark_all_read/'),
  remove: (id) => api.delete(`/notifications/${id}/`),
}

// ── Catalog ────────────────────────────────────────────────
export const uomsAPI = crud('/uoms')
export const categoriesAPI = crud('/categories')
export const productsAPI = {
  ...crud('/products'),
  stock: (id) => get(`/products/${id}/stock/`),
  updatePrice: act('/products', 'update_price'),
  priceFor: (customer, product, quantity = 1) => get('/products/price_for/', { customer, product, quantity }),
}
export const priceListsAPI = crud('/price-lists')

// ── Procurement ────────────────────────────────────────────
export const suppliersAPI = { ...crud('/suppliers'), statement: (id) => get(`/suppliers/${id}/statement/`) }
export const purchaseOrdersAPI = {
  ...crud('/purchase-orders'),
  approve: act('/purchase-orders', 'approve'),
  cancel: act('/purchase-orders', 'cancel'),
}
export const grnsAPI = { ...crud('/grns'), post: act('/grns', 'post') }

// ── Inventory ──────────────────────────────────────────────
export const warehousesAPI = crud('/warehouses')
export const stockBatchesAPI = {
  list: (p) => get('/stock-batches/', p),
  get: (id) => get(`/stock-batches/${id}/`),
  expiring: (days = 30) => get('/stock-batches/expiring/', { days }),
  quarantine: (id, reason) => post(`/stock-batches/${id}/quarantine/`, { reason }),
  release: act('/stock-batches', 'release'),
  markExpired: () => post('/stock-batches/mark_expired/'),
}
export const stockMovementsAPI = { list: (p) => get('/stock-movements/', p), get: (id) => get(`/stock-movements/${id}/`) }
export const stockTransfersAPI = {
  ...crud('/stock-transfers'),
  dispatch: act('/stock-transfers', 'dispatch'),
  receive: (id, received) => post(`/stock-transfers/${id}/receive/`, { received }),
  cancel: act('/stock-transfers', 'cancel'),
}
export const stockAdjustmentsAPI = {
  ...crud('/stock-adjustments'),
  approve: act('/stock-adjustments', 'approve'),
  reject: act('/stock-adjustments', 'reject'),
}
export const inventoryAPI = { levels: (p) => get('/inventory/levels/', p) }

// ── Production ─────────────────────────────────────────────
export const productionLinesAPI = crud('/production-lines')
export const bomsAPI = {
  ...crud('/boms'),
  requirements: (id, quantity, warehouse) => get(`/boms/${id}/requirements/`, { quantity, warehouse }),
}
export const productionPlansAPI = {
  ...crud('/production-plans'),
  approve: act('/production-plans', 'approve'),
  generateOrders: (id, source_warehouse, output_warehouse) =>
    post(`/production-plans/${id}/generate_orders/`, { source_warehouse, output_warehouse }),
}
export const productionOrdersAPI = {
  ...crud('/production-orders'),
  checkMaterials: (id) => get(`/production-orders/${id}/check_materials/`),
  release: act('/production-orders', 'release'),
  start: act('/production-orders', 'start'),
  complete: act('/production-orders', 'complete'), // {produced_quantity, rejected_quantity, batch_no, expiry_date}
  cancel: act('/production-orders', 'cancel'),
}
export const qualityChecksAPI = crud('/quality-checks')
export const downtimeAPI = { ...crud('/downtime'), close: act('/downtime', 'close') }

// ── Sales ──────────────────────────────────────────────────
export const routesAPI = crud('/routes')
export const customersAPI = {
  ...crud('/customers'),
  statement: (id, params) => get(`/customers/${id}/statement/`, params),
  updateCredit: act('/customers', 'update_credit'),
}
export const salesOrdersAPI = {
  ...crud('/sales-orders'),
  submit: act('/sales-orders', 'submit'),
  approve: (id, override_credit = false) => post(`/sales-orders/${id}/approve/`, { override_credit }),
  cancel: act('/sales-orders', 'cancel'),
  readyForDispatch: () => get('/sales-orders/ready_for_dispatch/'),
}
export const customerVisitsAPI = { ...crud('/customer-visits'), checkOut: act('/customer-visits', 'check_out') }
export const salesTargetsAPI = crud('/sales-targets')

// ── Distribution & fleet ───────────────────────────────────
export const vehiclesAPI = { ...crud('/vehicles'), compliance: () => get('/vehicles/compliance/') }
export const driversAPI = crud('/drivers')
export const tripsAPI = {
  ...crud('/trips'),
  addOrders: (id, order_ids) => post(`/trips/${id}/add_orders/`, { order_ids }),
  start: (id, start_odometer) => post(`/trips/${id}/start/`, { start_odometer }),
  complete: (id, end_odometer) => post(`/trips/${id}/complete/`, { end_odometer }),
  cancel: act('/trips', 'cancel'),
}
export const deliveriesAPI = {
  list: (p) => get('/deliveries/', p),
  get: (id) => get(`/deliveries/${id}/`),
  complete: act('/deliveries', 'complete'), // {status, items, received_by_name, empties_collected, cash_collected, ...}
  fail: (id, reason) => post(`/deliveries/${id}/fail/`, { reason }),
}
export const fuelLogsAPI = crud('/fuel-logs')
export const maintenanceAPI = crud('/maintenance')

// ── Finance ────────────────────────────────────────────────
export const accountsAPI = { ...crud('/accounts'), ledger: (id, params) => get(`/accounts/${id}/ledger/`, params) }
export const journalEntriesAPI = { ...crud('/journal-entries'), post: act('/journal-entries', 'post') }
export const invoicesAPI = {
  list: (p) => get('/invoices/', p),
  get: (id) => get(`/invoices/${id}/`),
  patch: (id, body) => api.patch(`/invoices/${id}/`, body).then((r) => r.data),
  overdue: (p) => get('/invoices/', { ...p, overdue: true }),
}
export const paymentsAPI = {
  list: (p) => get('/payments/', p),
  get: (id) => get(`/payments/${id}/`),
  create: (body) => post('/payments/', body),
}
export const mpesaAPI = {
  stkPush: (body) => post('/mpesa/stk-push/', body), // {customer, invoice?, phone, amount}
  status: (checkoutId) => get(`/mpesa/status/${checkoutId}/`),
}
export const supplierBillsAPI = crud('/supplier-bills')
export const supplierPaymentsAPI = {
  list: (p) => get('/supplier-payments/', p),
  get: (id) => get(`/supplier-payments/${id}/`),
  create: (body) => post('/supplier-payments/', body),
}
export const expenseCategoriesAPI = crud('/expense-categories')
export const expensesAPI = {
  ...crud('/expenses'),
  approve: act('/expenses', 'approve'),
  reject: act('/expenses', 'reject'),
  pay: act('/expenses', 'pay'),
}

// ── Reports ────────────────────────────────────────────────
export const reportsAPI = {
  dashboard: (p) => get('/reports/dashboard/', p),
  sales: (p) => get('/reports/sales/', p),
  production: (p) => get('/reports/production/', p),
  inventory: (p) => get('/reports/inventory/', p),
  arAging: (p) => get('/reports/ar-aging/', p),
  branches: (p) => get('/reports/branches/', p),
  reps: (p) => get('/reports/reps/', p),
  trialBalance: (p) => get('/reports/trial-balance/', p),
  profitLoss: (p) => get('/reports/profit-loss/', p),
}

export default api