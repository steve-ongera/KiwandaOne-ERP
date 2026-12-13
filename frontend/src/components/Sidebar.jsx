import { NavLink } from 'react-router-dom'
import { useAuth } from '../App.jsx'

// Roles (mirror backend User.Role)
export const ROLES = {
  ADMIN: 'ADMIN',
  GM: 'GENERAL_MANAGER',
  PRODUCTION: 'PRODUCTION_MANAGER',
  QUALITY: 'QUALITY_OFFICER',
  WAREHOUSE: 'WAREHOUSE_MANAGER',
  PROCUREMENT: 'PROCUREMENT_OFFICER',
  SALES_MANAGER: 'SALES_MANAGER',
  SALES_REP: 'SALES_REP',
  DISTRIBUTION: 'DISTRIBUTION_MANAGER',
  DRIVER: 'DRIVER',
  ACCOUNTANT: 'ACCOUNTANT',
}
const R = ROLES
const MANAGERS = [R.GM, R.PRODUCTION, R.QUALITY, R.WAREHOUSE, R.PROCUREMENT, R.SALES_MANAGER, R.DISTRIBUTION, R.ACCOUNTANT]

/**
 * Navigation follows the value chain: make → store → buy → sell → move → money → oversee.
 * `roles` omitted = everyone. ADMIN always sees everything. App.jsx builds its routes from this list.
 */
export const NAV_GROUPS = [
  {
    title: 'Overview',
    items: [{ path: '/dashboard', label: 'Dashboard', icon: 'bi-speedometer2' }],
  },
  {
    title: 'Make', hint: 'production',
    items: [
      { path: '/production/orders', label: 'Production orders', icon: 'bi-gear-wide-connected', roles: [R.GM, R.PRODUCTION, R.QUALITY, R.WAREHOUSE, R.ACCOUNTANT] },
      { path: '/production/plans', label: 'Production plans', icon: 'bi-calendar3-range', roles: [R.GM, R.PRODUCTION, R.WAREHOUSE, R.PROCUREMENT, R.SALES_MANAGER, R.QUALITY] },
      { path: '/production/boms', label: 'Bills of materials', icon: 'bi-diagram-3', roles: [R.GM, R.PRODUCTION, R.QUALITY, R.WAREHOUSE, R.PROCUREMENT, R.ACCOUNTANT] },
      { path: '/production/lines', label: 'Production lines', icon: 'bi-cpu', roles: [R.GM, R.PRODUCTION, R.QUALITY, R.WAREHOUSE] },
      { path: '/production/quality', label: 'Quality checks', icon: 'bi-clipboard2-check', roles: [R.GM, R.QUALITY, R.PRODUCTION, R.WAREHOUSE] },
      { path: '/production/downtime', label: 'Machine downtime', icon: 'bi-exclamation-octagon', roles: [R.GM, R.PRODUCTION, R.QUALITY] },
    ],
  },
  {
    title: 'Store', hint: 'inventory',
    items: [
      { path: '/inventory/stock', label: 'Stock levels', icon: 'bi-boxes', roles: [R.GM, R.WAREHOUSE, R.PRODUCTION, R.PROCUREMENT, R.SALES_MANAGER, R.SALES_REP, R.DISTRIBUTION, R.ACCOUNTANT] },
      { path: '/inventory/batches', label: 'Batches & expiry', icon: 'bi-upc-scan', roles: [R.GM, R.WAREHOUSE, R.QUALITY, R.PRODUCTION, R.SALES_MANAGER, R.DISTRIBUTION, R.ACCOUNTANT, R.PROCUREMENT] },
      { path: '/inventory/movements', label: 'Stock movements', icon: 'bi-arrow-left-right', roles: [R.GM, R.WAREHOUSE, R.PRODUCTION, R.ACCOUNTANT, R.PROCUREMENT] },
      { path: '/inventory/transfers', label: 'Branch transfers', icon: 'bi-truck-flatbed', roles: [R.GM, R.WAREHOUSE, R.DISTRIBUTION, R.PRODUCTION] },
      { path: '/inventory/adjustments', label: 'Adjustments', icon: 'bi-sliders', roles: [R.GM, R.WAREHOUSE, R.ACCOUNTANT] },
      { path: '/inventory/warehouses', label: 'Warehouses', icon: 'bi-building', roles: MANAGERS },
      { path: '/inventory/products', label: 'Products & materials', icon: 'bi-box-seam' },
      { path: '/inventory/categories', label: 'Categories & units', icon: 'bi-tags', roles: [R.GM, R.PRODUCTION, R.WAREHOUSE, R.PROCUREMENT, R.SALES_MANAGER] },
    ],
  },
  {
    title: 'Buy', hint: 'procurement',
    items: [
      { path: '/procurement/purchase-orders', label: 'Purchase orders', icon: 'bi-cart-check', roles: [R.GM, R.PROCUREMENT, R.WAREHOUSE, R.ACCOUNTANT, R.PRODUCTION] },
      { path: '/procurement/grns', label: 'Goods received', icon: 'bi-box-arrow-in-down', roles: [R.GM, R.WAREHOUSE, R.PROCUREMENT, R.ACCOUNTANT, R.QUALITY] },
      { path: '/procurement/suppliers', label: 'Suppliers', icon: 'bi-person-vcard', roles: [R.GM, R.PROCUREMENT, R.WAREHOUSE, R.ACCOUNTANT, R.PRODUCTION] },
    ],
  },
  {
    title: 'Sell', hint: 'sales',
    items: [
      { path: '/sales/orders', label: 'Sales orders', icon: 'bi-receipt', roles: [R.GM, R.SALES_MANAGER, R.SALES_REP, R.DISTRIBUTION, R.WAREHOUSE, R.ACCOUNTANT] },
      { path: '/sales/customers', label: 'Customers', icon: 'bi-shop', roles: [R.GM, R.SALES_MANAGER, R.SALES_REP, R.ACCOUNTANT, R.DISTRIBUTION, R.DRIVER] },
      { path: '/sales/routes', label: 'Routes', icon: 'bi-signpost-split', roles: [R.GM, R.SALES_MANAGER, R.DISTRIBUTION, R.SALES_REP, R.DRIVER] },
      { path: '/sales/visits', label: 'Customer visits', icon: 'bi-geo-alt', roles: [R.GM, R.SALES_MANAGER, R.SALES_REP] },
      { path: '/sales/targets', label: 'Sales targets', icon: 'bi-bullseye', roles: [R.GM, R.SALES_MANAGER, R.SALES_REP] },
      { path: '/sales/price-lists', label: 'Price lists', icon: 'bi-currency-exchange', roles: [R.GM, R.SALES_MANAGER, R.ACCOUNTANT, R.SALES_REP] },
    ],
  },
  {
    title: 'Move', hint: 'distribution',
    items: [
      { path: '/distribution/trips', label: 'Delivery trips', icon: 'bi-truck', roles: [R.GM, R.DISTRIBUTION, R.DRIVER, R.SALES_MANAGER, R.WAREHOUSE, R.ACCOUNTANT] },
      { path: '/distribution/deliveries', label: 'Deliveries', icon: 'bi-box2-heart', roles: [R.GM, R.DISTRIBUTION, R.DRIVER, R.SALES_MANAGER, R.ACCOUNTANT] },
      { path: '/distribution/vehicles', label: 'Fleet', icon: 'bi-car-front', roles: [R.GM, R.DISTRIBUTION, R.DRIVER, R.WAREHOUSE, R.ACCOUNTANT] },
      { path: '/distribution/drivers', label: 'Drivers', icon: 'bi-person-badge', roles: [R.GM, R.DISTRIBUTION] },
      { path: '/distribution/fuel', label: 'Fuel logs', icon: 'bi-fuel-pump', roles: [R.GM, R.DISTRIBUTION, R.DRIVER, R.ACCOUNTANT] },
      { path: '/distribution/maintenance', label: 'Maintenance', icon: 'bi-wrench-adjustable', roles: [R.GM, R.DISTRIBUTION, R.ACCOUNTANT] },
    ],
  },
  {
    title: 'Money', hint: 'finance',
    items: [
      { path: '/finance/invoices', label: 'Invoices', icon: 'bi-file-earmark-text', roles: [R.GM, R.ACCOUNTANT, R.SALES_MANAGER, R.SALES_REP] },
      { path: '/finance/payments', label: 'Receipts', icon: 'bi-cash-coin', roles: [R.GM, R.ACCOUNTANT, R.SALES_MANAGER, R.SALES_REP, R.DRIVER] },
      { path: '/finance/expenses', label: 'Expenses', icon: 'bi-wallet2', roles: [R.GM, R.ACCOUNTANT, R.DISTRIBUTION, R.PRODUCTION, R.WAREHOUSE] },
      { path: '/finance/supplier-bills', label: 'Supplier bills', icon: 'bi-file-earmark-minus', roles: [R.GM, R.ACCOUNTANT, R.PROCUREMENT] },
      { path: '/finance/supplier-payments', label: 'Supplier payments', icon: 'bi-send-check', roles: [R.GM, R.ACCOUNTANT, R.PROCUREMENT] },
      { path: '/finance/journals', label: 'Journal entries', icon: 'bi-journal-text', roles: [R.GM, R.ACCOUNTANT] },
      { path: '/finance/accounts', label: 'Chart of accounts', icon: 'bi-list-columns-reverse', roles: [R.GM, R.ACCOUNTANT] },
    ],
  },
  {
    title: 'Oversee', hint: 'reports',
    items: [
      { path: '/reports/sales', label: 'Sales report', icon: 'bi-graph-up-arrow', roles: [R.GM, R.SALES_MANAGER, R.ACCOUNTANT] },
      { path: '/reports/production', label: 'Production report', icon: 'bi-bar-chart-steps', roles: [R.GM, R.PRODUCTION, R.QUALITY, R.ACCOUNTANT] },
      { path: '/reports/inventory', label: 'Inventory valuation', icon: 'bi-clipboard-data', roles: [R.GM, R.WAREHOUSE, R.PROCUREMENT, R.PRODUCTION, R.ACCOUNTANT] },
      { path: '/reports/ar-aging', label: 'Receivables aging', icon: 'bi-hourglass-split', roles: [R.GM, R.ACCOUNTANT, R.SALES_MANAGER] },
      { path: '/reports/reps', label: 'Rep performance', icon: 'bi-trophy', roles: [R.GM, R.SALES_MANAGER] },
      { path: '/reports/branches', label: 'Branch performance', icon: 'bi-buildings', roles: [R.GM] },
      { path: '/reports/profit-loss', label: 'Profit & loss', icon: 'bi-pie-chart', roles: [R.GM, R.ACCOUNTANT] },
      { path: '/reports/trial-balance', label: 'Trial balance', icon: 'bi-scale', roles: [R.GM, R.ACCOUNTANT] },
    ],
  },
  {
    title: 'Admin',
    items: [
      { path: '/admin/users', label: 'Users & roles', icon: 'bi-people', roles: [] },
      { path: '/admin/branches', label: 'Branches', icon: 'bi-diagram-2', roles: [] },
      { path: '/admin/audit-log', label: 'Audit log', icon: 'bi-shield-check', roles: [] },
    ],
  },
]

export const ALL_NAV_ITEMS = NAV_GROUPS.flatMap((g) => g.items.map((i) => ({ ...i, group: g.title })))

export const canAccess = (user, roles) => {
  if (!user) return false
  if (user.role === ROLES.ADMIN || user.is_superuser) return true
  if (!roles) return true
  return roles.includes(user.role)
}

export const initials = (name = '') =>
  name.split(' ').filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join('') || 'U'

export default function Sidebar({ onNavigate }) {
  const { user, logout } = useAuth()

  const groups = NAV_GROUPS
    .map((g) => ({ ...g, items: g.items.filter((i) => canAccess(user, i.roles)) }))
    .filter((g) => g.items.length)

  return (
    <aside className="sidebar" aria-label="Main navigation">
      <div className="sidebar-brand">
        <div className="brand-mark"><i className="bi bi-buildings-fill" /></div>
        <div className="brand-name">Kiwanda<span>One</span></div>
      </div>

      <nav className="sidebar-nav">
        {groups.map((group) => (
          <div className="nav-group" key={group.title}>
            <div className="nav-group-title">
              {group.title}
              {group.hint && <small>{group.hint}</small>}
            </div>
            {group.items.map((item) => (
              <NavLink
                key={item.path}
                to={item.path}
                className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
                title={item.label}
                onClick={onNavigate}
              >
                <i className={`bi ${item.icon}`} aria-hidden="true" />
                <span>{item.label}</span>
              </NavLink>
            ))}
          </div>
        ))}
      </nav>

      <div className="sidebar-footer">
        <div className="avatar">{initials(user?.full_name)}</div>
        <div className="who">
          <strong>{user?.full_name}</strong>
          <span>{user?.role_display}</span>
        </div>
        <button className="icon-btn" onClick={logout} title="Sign out" style={{ marginLeft: 'auto', color: 'var(--on-ink-muted)' }}>
          <i className="bi bi-box-arrow-right" />
        </button>
      </div>
    </aside>
  )
}
