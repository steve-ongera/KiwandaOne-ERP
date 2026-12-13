import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../App.jsx'
import { errorMessage, formatKES, formatNumber, reportsAPI } from '../services/api.js'

function Kpi({ label, value, tone, to }) {
  const body = (
    <div className={`kpi${tone ? ` ${tone}` : ''}`}>
      <div className="label">{label}</div>
      <div className="value">{value}</div>
    </div>
  )
  return to ? <Link to={to} style={{ color: 'inherit' }}>{body}</Link> : body
}

function TrendBars({ data }) {
  const max = Math.max(1, ...data.flatMap((d) => [Number(d.sales), Number(d.collections)]))
  if (!data.length) return <div className="table-empty">Sales appear here once invoices are raised.</div>
  return (
    <div style={{ display: 'flex', alignItems: 'flex-end', gap: 18, height: 200, padding: '8px 4px 0' }}>
      {data.map((d) => (
        <div key={d.month} style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6, height: '100%' }}>
          <div style={{ flex: 1, width: '100%', display: 'flex', alignItems: 'flex-end', justifyContent: 'center', gap: 4 }}>
            <div title={`Sales ${formatKES(d.sales)}`}
              style={{ width: '40%', maxWidth: 28, height: `${(d.sales / max) * 100}%`, background: 'var(--teal)', borderRadius: '4px 4px 0 0' }} />
            <div title={`Collections ${formatKES(d.collections)}`}
              style={{ width: '40%', maxWidth: 28, height: `${(d.collections / max) * 100}%`, background: 'var(--amber)', borderRadius: '4px 4px 0 0' }} />
          </div>
          <small className="muted">{d.month}</small>
        </div>
      ))}
    </div>
  )
}

export default function Dashboard() {
  const { user, branch } = useAuth()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    setError('')
    reportsAPI.dashboard().then(setData).catch((e) => setError(errorMessage(e)))
  }, [branch])

  if (error) return <div className="alert alert-danger"><i className="bi bi-exclamation-circle" />{error}</div>
  if (!data) return <div className="page-loading"><div className="spinner" aria-label="Loading dashboard" /></div>

  const firstName = user?.first_name || user?.full_name?.split(' ')[0] || ''
  const today = new Date().toLocaleDateString('en-KE', { weekday: 'long', day: 'numeric', month: 'long' })

  return (
    <>
      <div className="page-header">
        <div>
          <h2>Habari, {firstName}</h2>
          <p>{today}</p>
        </div>
      </div>

      <div className="kpi-grid" style={{ marginBottom: 14 }}>
        <Kpi label="Sales today" value={formatKES(data.sales_today)} to="/finance/invoices" />
        <Kpi label="Sales this month" value={formatKES(data.sales_month)} to="/reports/sales" />
        <Kpi label="Collected this month" value={formatKES(data.collections_month)} to="/finance/payments" />
        <Kpi label="Owed by customers" value={formatKES(data.receivables)} tone={data.overdue_invoices ? 'warn' : ''} to="/reports/ar-aging" />
      </div>

      <div className="kpi-grid" style={{ marginBottom: 20 }}>
        <Kpi label="Orders awaiting approval" value={data.orders_pending_approval} tone={data.orders_pending_approval ? 'warn' : ''} to="/sales/orders" />
        <Kpi label="Approved, not yet loaded" value={data.orders_awaiting_dispatch} to="/distribution/trips" />
        <Kpi label="Trucks on the road" value={data.active_trips} to="/distribution/trips" />
        <Kpi label="Production runs in progress" value={data.production_in_progress} to="/production/orders" />
        <Kpi label="Units produced this month" value={formatNumber(data.units_produced_month)} to="/reports/production" />
        <Kpi label="Items below reorder level" value={data.low_stock_items} tone={data.low_stock_items ? 'alert' : ''} to="/inventory/stock" />
        <Kpi label="Batches expiring in 30 days" value={data.expiring_batches_30d} tone={data.expiring_batches_30d ? 'warn' : ''} to="/inventory/batches" />
        <Kpi label="Overdue invoices" value={data.overdue_invoices} tone={data.overdue_invoices ? 'alert' : ''} to="/finance/invoices" />
      </div>

      <div className="dash-grid">
        <div className="card">
          <div className="card-header">
            <h3>Sales vs collections</h3>
            <div style={{ display: 'flex', gap: 14, fontSize: 'var(--fs-xs)' }}>
              <span><i className="bi bi-square-fill" style={{ color: 'var(--teal)' }} /> Sales</span>
              <span><i className="bi bi-square-fill" style={{ color: 'var(--amber)' }} /> Collections</span>
            </div>
          </div>
          <div className="card-body"><TrendBars data={data.sales_trend} /></div>
        </div>

        <div className="card">
          <div className="card-header"><h3>Top products this month</h3></div>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Product</th><th className="right">Qty</th><th className="right">Value</th></tr></thead>
              <tbody>
                {data.top_products.length === 0 ? (
                  <tr><td colSpan={3} className="table-empty">No deliveries this month yet.</td></tr>
                ) : data.top_products.map((p) => (
                  <tr key={p.name}>
                    <td>{p.name}</td>
                    <td className="right num">{formatNumber(p.quantity)}</td>
                    <td className="right num">{formatKES(p.value)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="card-body" style={{ borderTop: '1px solid var(--border)' }}>
            <div className="muted" style={{ fontSize: 'var(--fs-sm)' }}>Stock value on hand</div>
            <div className="num" style={{ fontSize: '1.6rem', fontWeight: 600 }}>{formatKES(data.inventory_value)}</div>
          </div>
        </div>
      </div>
    </>
  )
}
