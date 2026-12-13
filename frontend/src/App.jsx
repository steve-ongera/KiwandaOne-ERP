import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import AppLayout from './components/AppLayout.jsx'
import { ALL_NAV_ITEMS, canAccess } from './components/Sidebar.jsx'
import { authAPI, session, tokens } from './services/api.js'

// Shared pages
import Login from './pages/auth/Login.jsx'
import Dashboard from './pages/Dashboard.jsx'
import Profile from './pages/Profile.jsx'
import NotFound from './pages/NotFound.jsx'
import NoAccess from './pages/NoAccess.jsx'

// Module pages
import ProductionOrders from './pages/production/ProductionOrders.jsx'
import ProductionPlans from './pages/production/ProductionPlans.jsx'
import BOMs from './pages/production/BOMs.jsx'
import ProductionLines from './pages/production/ProductionLines.jsx'
import QualityChecks from './pages/production/QualityChecks.jsx'
import Downtime from './pages/production/Downtime.jsx'
import StockLevels from './pages/inventory/StockLevels.jsx'
import Batches from './pages/inventory/Batches.jsx'
import StockMovements from './pages/inventory/StockMovements.jsx'
import StockTransfers from './pages/inventory/StockTransfers.jsx'
import StockAdjustments from './pages/inventory/StockAdjustments.jsx'
import Warehouses from './pages/inventory/Warehouses.jsx'
import Products from './pages/inventory/Products.jsx'
import Categories from './pages/inventory/Categories.jsx'
import PurchaseOrders from './pages/procurement/PurchaseOrders.jsx'
import GRNs from './pages/procurement/GRNs.jsx'
import Suppliers from './pages/procurement/Suppliers.jsx'
import SalesOrders from './pages/sales/SalesOrders.jsx'
import Customers from './pages/sales/Customers.jsx'
import SalesRoutes from './pages/sales/SalesRoutes.jsx'
import CustomerVisits from './pages/sales/CustomerVisits.jsx'
import SalesTargets from './pages/sales/SalesTargets.jsx'
import PriceLists from './pages/sales/PriceLists.jsx'
import Trips from './pages/distribution/Trips.jsx'
import Deliveries from './pages/distribution/Deliveries.jsx'
import Vehicles from './pages/distribution/Vehicles.jsx'
import Drivers from './pages/distribution/Drivers.jsx'
import FuelLogs from './pages/distribution/FuelLogs.jsx'
import Maintenance from './pages/distribution/Maintenance.jsx'
import Invoices from './pages/finance/Invoices.jsx'
import Payments from './pages/finance/Payments.jsx'
import Expenses from './pages/finance/Expenses.jsx'
import SupplierBills from './pages/finance/SupplierBills.jsx'
import SupplierPayments from './pages/finance/SupplierPayments.jsx'
import JournalEntries from './pages/finance/JournalEntries.jsx'
import Accounts from './pages/finance/Accounts.jsx'
import SalesReport from './pages/reports/SalesReport.jsx'
import ProductionReport from './pages/reports/ProductionReport.jsx'
import InventoryReport from './pages/reports/InventoryReport.jsx'
import ARAging from './pages/reports/ARAging.jsx'
import RepPerformance from './pages/reports/RepPerformance.jsx'
import BranchPerformance from './pages/reports/BranchPerformance.jsx'
import ProfitLoss from './pages/reports/ProfitLoss.jsx'
import TrialBalance from './pages/reports/TrialBalance.jsx'
import Users from './pages/admin/Users.jsx'
import Branches from './pages/admin/Branches.jsx'
import AuditLog from './pages/admin/AuditLog.jsx'

// Path → page component. Roles come from NAV_GROUPS in Sidebar.jsx, so menu and route guard always agree.
const PAGES = {
  '/dashboard': Dashboard,
  '/production/orders': ProductionOrders,
  '/production/plans': ProductionPlans,
  '/production/boms': BOMs,
  '/production/lines': ProductionLines,
  '/production/quality': QualityChecks,
  '/production/downtime': Downtime,
  '/inventory/stock': StockLevels,
  '/inventory/batches': Batches,
  '/inventory/movements': StockMovements,
  '/inventory/transfers': StockTransfers,
  '/inventory/adjustments': StockAdjustments,
  '/inventory/warehouses': Warehouses,
  '/inventory/products': Products,
  '/inventory/categories': Categories,
  '/procurement/purchase-orders': PurchaseOrders,
  '/procurement/grns': GRNs,
  '/procurement/suppliers': Suppliers,
  '/sales/orders': SalesOrders,
  '/sales/customers': Customers,
  '/sales/routes': SalesRoutes,
  '/sales/visits': CustomerVisits,
  '/sales/targets': SalesTargets,
  '/sales/price-lists': PriceLists,
  '/distribution/trips': Trips,
  '/distribution/deliveries': Deliveries,
  '/distribution/vehicles': Vehicles,
  '/distribution/drivers': Drivers,
  '/distribution/fuel': FuelLogs,
  '/distribution/maintenance': Maintenance,
  '/finance/invoices': Invoices,
  '/finance/payments': Payments,
  '/finance/expenses': Expenses,
  '/finance/supplier-bills': SupplierBills,
  '/finance/supplier-payments': SupplierPayments,
  '/finance/journals': JournalEntries,
  '/finance/accounts': Accounts,
  '/reports/sales': SalesReport,
  '/reports/production': ProductionReport,
  '/reports/inventory': InventoryReport,
  '/reports/ar-aging': ARAging,
  '/reports/reps': RepPerformance,
  '/reports/branches': BranchPerformance,
  '/reports/profit-loss': ProfitLoss,
  '/reports/trial-balance': TrialBalance,
  '/admin/users': Users,
  '/admin/branches': Branches,
  '/admin/audit-log': AuditLog,
}

// ─────────────────────────────────────────────────────────────
// Auth context
// ─────────────────────────────────────────────────────────────
const AuthContext = createContext(null)
export const useAuth = () => useContext(AuthContext)

function AuthProvider({ children }) {
  const [user, setUser] = useState(() => (tokens.access ? session.getUser() : null))
  const [branch, setBranchState] = useState(session.getBranch())
  const [checking, setChecking] = useState(Boolean(tokens.access))
  const navigate = useNavigate()

  // Re-validate the stored session on load so role/branch changes made by an admin apply
  useEffect(() => {
    if (!tokens.access) return
    authAPI.me()
      .then((me) => { setUser(me); session.setUser(me) })
      .catch(() => { tokens.clear(); setUser(null) })
      .finally(() => setChecking(false))
  }, [])

  const login = useCallback(async (username, password) => {
    const me = await authAPI.login(username, password)
    setUser(me)
    return me
  }, [])

  const logout = useCallback(() => {
    authAPI.logout()
    setUser(null)
    setBranchState('')
    navigate('/login', { replace: true })
  }, [navigate])

  const setBranch = useCallback((id) => {
    session.setBranch(id)
    setBranchState(id) // pages list `branch` in their effect deps to reload
  }, [])

  const hasRole = useCallback((roles) => canAccess(user, roles), [user])

  const value = useMemo(
    () => ({ user, setUser, login, logout, branch, setBranch, hasRole, checking }),
    [user, login, logout, branch, setBranch, hasRole, checking]
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

// ─────────────────────────────────────────────────────────────
// Route guards
// ─────────────────────────────────────────────────────────────
function RequireAuth({ children }) {
  const { user, checking } = useAuth()
  const location = useLocation()
  if (checking) return <div className="page-loading"><div className="spinner" aria-label="Loading" /></div>
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  return children
}

function RequireRole({ roles, children }) {
  const { hasRole } = useAuth()
  return hasRole(roles) ? children : <NoAccess />
}

// ─────────────────────────────────────────────────────────────
// App
// ─────────────────────────────────────────────────────────────
export default function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route element={<RequireAuth><AppLayout /></RequireAuth>}>
          <Route index element={<Navigate to="/dashboard" replace />} />
          {ALL_NAV_ITEMS.map(({ path, roles }) => {
            const Page = PAGES[path] || NotFound
            return <Route key={path} path={path} element={<RequireRole roles={roles}><Page /></RequireRole>} />
          })}
          <Route path="/profile" element={<Profile />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </AuthProvider>
  )
}