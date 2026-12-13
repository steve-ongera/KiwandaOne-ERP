import { useEffect, useState } from 'react'
import { useAuth } from '../../App.jsx'
import SupplierPaymentForm from '../../components/SupplierPaymentForm.jsx'
import {
  Alert, Field, Modal, PageHeader, Pagination, SearchInput, SearchSelect, StatCard, StatusBadge, TableState,
  fmtDate, monthStartISO, todayISO, useDebounce, useOptions, usePagedList,
} from '../../components/ui.jsx'
import { branchesAPI, errorMessage, formatKES, normalizeList, supplierPaymentsAPI, suppliersAPI } from '../../services/api.js'

const METHOD_LABEL = { BANK: 'Bank transfer', MPESA: 'M-Pesa', CHEQUE: 'Cheque', CASH: 'Cash' }
const METHOD_ICON = { BANK: 'bi-bank', MPESA: 'bi-phone', CHEQUE: 'bi-card-text', CASH: 'bi-cash' }

function NewPayment({ user, onClose, onSaved }) {
  const branches = useOptions(() => branchesAPI.all({ branch: '' }), [])
  const [supplier, setSupplier] = useState(null)
  const [branch, setBranch] = useState(user?.branch || '')
  const locked = Boolean(user?.branch) && !['ADMIN', 'GENERAL_MANAGER'].includes(user.role)

  return (
    <Modal title="Pay a supplier" onClose={onClose} size="lg">
      <div style={{ display: 'grid', gap: 14 }}>
        <div className="form-grid">
          <Field label="Supplier" required>
            <SearchSelect value={supplier} onChange={setSupplier} placeholder="Search suppliers"
              fetcher={(q) => suppliersAPI.list({ search: q, page_size: 15 })}
              getLabel={(s) => s.name} getSub={(s) => `${s.code} · we owe ${formatKES(s.current_balance)}`} />
          </Field>
          <Field label="Paid from branch" required>
            <select className="select" value={branch} onChange={(e) => setBranch(e.target.value)} disabled={locked}>
              <option value="">Select branch…</option>
              {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </select>
          </Field>
        </div>
        {supplier
          ? <SupplierPaymentForm key={`${supplier.id}-${branch}`} supplier={supplier} branch={branch} onCancel={onClose} onSaved={() => onSaved('Supplier payment recorded.')} />
          : <Alert type="info">Choose a supplier to see their open bills.</Alert>}
      </div>
    </Modal>
  )
}

// ── Payment detail ─────────────────────────────────────────
function PaymentDetail({ payment, onClose }) {
  return (
    <Modal title={`Payment ${payment.payment_number}`} subtitle={payment.supplier_name} onClose={onClose}>
      <div className="detail-grid">
        <div><div className="k">Amount</div><div className="v num" style={{ fontSize: '1.4rem' }}>{formatKES(payment.amount)}</div></div>
        <div><div className="k">Date</div><div className="v">{fmtDate(payment.payment_date)}</div></div>
        <div><div className="k">Method</div><div className="v"><i className={`bi ${METHOD_ICON[payment.method]}`} /> {METHOD_LABEL[payment.method]}</div></div>
        <div><div className="k">Reference</div><div className="v">{payment.reference || '—'}</div></div>
        <div><div className="k">Applied to bill</div><div className="v">{payment.bill_number || 'Advance (no bill)'}</div></div>
        <div><div className="k">Paid by</div><div className="v">{payment.paid_by_name || '—'}</div></div>
      </div>
      {payment.notes && <p className="muted" style={{ margin: 0 }}>{payment.notes}</p>}
    </Modal>
  )
}

// ── Supplier statement ─────────────────────────────────────
function Statement({ supplierId, onClose }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => { suppliersAPI.statement(supplierId).then(setData).catch((e) => setError(errorMessage(e))) }, [supplierId])

  return (
    <Modal title={data ? data.supplier.name : 'Supplier statement'} subtitle={data && `${data.supplier.code} · ${data.supplier.payment_terms_days}-day terms`} size="lg" onClose={onClose}>
      {error && <Alert>{error}</Alert>}
      {!data && !error && <div className="page-loading"><div className="spinner" /></div>}
      {data && (
        <>
          <div className="detail-grid">
            <div><div className="k">We owe</div><div className="v num" style={{ fontSize: '1.4rem', color: Number(data.supplier.current_balance) > 0 ? 'var(--red)' : undefined }}>{formatKES(data.supplier.current_balance)}</div></div>
            <div><div className="k">Phone</div><div className="v">{data.supplier.phone || '—'}</div></div>
            <div><div className="k">KRA PIN</div><div className="v">{data.supplier.kra_pin || '—'}</div></div>
          </div>
          <h4 style={{ marginBottom: 8 }}>Recent bills</h4>
          <div className="card table-wrap" style={{ marginBottom: 16 }}>
            <table className="table">
              <thead><tr><th>Bill</th><th>Date</th><th>Due</th><th className="right">Total</th><th className="right">Balance</th><th>Status</th></tr></thead>
              <tbody>
                {data.bills.length === 0 && <tr><td colSpan={6} className="table-empty">No bills.</td></tr>}
                {data.bills.map((b) => (
                  <tr key={b.id}><td className="num">{b.bill_number}</td><td>{fmtDate(b.bill_date)}</td><td>{fmtDate(b.due_date)}</td>
                    <td className="right num">{formatKES(b.total)}</td><td className="right num">{formatKES(b.balance)}</td><td><StatusBadge status={b.status} /></td></tr>
                ))}
              </tbody>
            </table>
          </div>
          <h4 style={{ marginBottom: 8 }}>Recent payments</h4>
          <div className="card table-wrap">
            <table className="table">
              <thead><tr><th>Payment</th><th>Date</th><th>Method</th><th>Reference</th><th className="right">Amount</th></tr></thead>
              <tbody>
                {data.payments.length === 0 && <tr><td colSpan={5} className="table-empty">No payments.</td></tr>}
                {data.payments.map((p) => (
                  <tr key={p.id}><td className="num">{p.payment_number}</td><td>{fmtDate(p.payment_date)}</td><td>{METHOD_LABEL[p.method]}</td>
                    <td>{p.reference || '—'}</td><td className="right num">{formatKES(p.amount)}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Modal>
  )
}

// ── Supplier balances tab ──────────────────────────────────
function Balances({ onOpen, refreshKey }) {
  const [search, setSearch] = useState('')
  const debounced = useDebounce(search)
  const [owingOnly, setOwingOnly] = useState(true)
  const { rows, count, page, setPage, loading, error } = usePagedList(
    (p) => suppliersAPI.list(p), { search: debounced, ordering: '-current_balance', is_active: true }, [refreshKey]
  )
  const shown = owingOnly ? rows.filter((r) => Number(r.current_balance) > 0) : rows

  return (
    <div className="card">
      <div className="toolbar">
        <SearchInput value={search} onChange={setSearch} placeholder="Search suppliers" />
        <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 'var(--fs-sm)' }}>
          <input type="checkbox" checked={owingOnly} onChange={(e) => setOwingOnly(e.target.checked)} /> Only suppliers we owe
        </label>
      </div>
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Supplier</th><th>Contact</th><th>Terms</th><th className="right">We owe</th><th /></tr></thead>
          <tbody>
            <TableState loading={loading} error={error} empty={!shown.length} colSpan={5} emptyText="Nothing owed to suppliers." />
            {!loading && shown.map((s) => (
              <tr key={s.id} className="clickable" onClick={() => onOpen(s.id)}>
                <td><strong>{s.name}</strong><div className="muted" style={{ fontSize: 'var(--fs-xs)' }}>{s.code}</div></td>
                <td>{s.contact_person || '—'}<div className="muted" style={{ fontSize: 'var(--fs-xs)' }}>{s.phone}</div></td>
                <td>{s.payment_terms_days} days</td>
                <td className="right num" style={{ color: Number(s.current_balance) > 0 ? 'var(--red)' : undefined }}>{formatKES(s.current_balance)}</td>
                <td className="right"><span className="muted">Statement <i className="bi bi-chevron-right" /></span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Pagination page={page} count={count} onPage={setPage} />
    </div>
  )
}

export default function SupplierPayments() {
  const { user, hasRole, branch } = useAuth()
  const [search, setSearch] = useState('')
  const [method, setMethod] = useState('')
  const [from, setFrom] = useState(monthStartISO())
  const [to, setTo] = useState(todayISO())
  const debounced = useDebounce(search)
  const [creating, setCreating] = useState(false)
  const [notice, setNotice] = useState('')
  const [tab, setTab] = useState('payments')
  const [openPayment, setOpenPayment] = useState(null)
  const [statementId, setStatementId] = useState(null)
  const [version, setVersion] = useState(0)
  const [totals, setTotals] = useState({ all: 0, byMethod: {} })
  const canPay = hasRole(['ACCOUNTANT'])

  const { rows, count, page, setPage, loading, error, reload } = usePagedList(
    (p) => supplierPaymentsAPI.list(p),
    { search: debounced, method, payment_date__gte: from, payment_date__lte: to, ordering: '-payment_date' },
    [branch]
  )

  useEffect(() => {
    supplierPaymentsAPI.list({ search: debounced, method, payment_date__gte: from, payment_date__lte: to, page_size: 1000 }).then((d) => {
      const byMethod = {}
      let all = 0
      normalizeList(d).forEach((p) => { all += Number(p.amount); byMethod[p.method] = (byMethod[p.method] || 0) + Number(p.amount) })
      setTotals({ all, byMethod })
    }).catch(() => {})
  }, [debounced, method, from, to, branch, count])

  return (
    <>
      <PageHeader title="Supplier payments" subtitle="Money paid out to suppliers. Each payment reduces what you owe and posts to the ledger.">
        {canPay && <button className="btn btn-primary" onClick={() => setCreating(true)}><i className="bi bi-plus-lg" /> Pay supplier</button>}
      </PageHeader>

      <div className="kpi-grid" style={{ marginBottom: 16 }}>
        <StatCard label="Paid in period" value={formatKES(totals.all)} sub={`${count} payment${count === 1 ? '' : 's'}`} />
        {Object.keys(METHOD_LABEL).map((m) => <StatCard key={m} label={METHOD_LABEL[m]} value={formatKES(totals.byMethod[m] || 0)} />)}
      </div>

      {notice && <Alert type="success" onClose={() => setNotice('')}>{notice}</Alert>}

      <div className="tabs">
        <button className={`tab${tab === 'payments' ? ' active' : ''}`} onClick={() => setTab('payments')}>Payments made</button>
        <button className={`tab${tab === 'balances' ? ' active' : ''}`} onClick={() => setTab('balances')}>Supplier balances</button>
      </div>

      {tab === 'balances' && <Balances onOpen={setStatementId} refreshKey={version} />}

      {tab === 'payments' && <div className="card">
        <div className="toolbar">
          <SearchInput value={search} onChange={setSearch} placeholder="Payment no., supplier or reference" />
          <div className="filters">
            <select className="select" value={method} onChange={(e) => setMethod(e.target.value)} aria-label="Method">
              <option value="">All methods</option>
              {Object.entries(METHOD_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
            <input className="input" type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} aria-label="From" />
            <input className="input" type="date" value={to} min={from} max={todayISO()} onChange={(e) => setTo(e.target.value)} aria-label="To" />
          </div>
        </div>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Payment</th><th>Date</th><th>Supplier</th><th>Bill</th><th>Method</th><th>Reference</th><th>Paid by</th><th className="right">Amount</th></tr></thead>
            <tbody>
              <TableState loading={loading} error={error} empty={!rows.length} colSpan={8} emptyText="No supplier payments in this period." />
              {!loading && rows.map((p) => (
                <tr key={p.id} className="clickable" onClick={() => setOpenPayment(p)}>
                  <td className="num"><strong>{p.payment_number}</strong></td>
                  <td>{fmtDate(p.payment_date)}</td>
                  <td>{p.supplier_name}</td>
                  <td>{p.bill_number || <span className="muted">Advance</span>}</td>
                  <td><i className={`bi ${METHOD_ICON[p.method]}`} /> {METHOD_LABEL[p.method]}</td>
                  <td>{p.reference || '—'}</td>
                  <td>{p.paid_by_name || '—'}</td>
                  <td className="right num">{formatKES(p.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Pagination page={page} count={count} onPage={setPage} />
      </div>}

      {openPayment && <PaymentDetail payment={openPayment} onClose={() => setOpenPayment(null)} />}
      {statementId && <Statement supplierId={statementId} onClose={() => setStatementId(null)} />}
      {creating && <NewPayment user={user} onClose={() => setCreating(false)} onSaved={(m) => { setCreating(false); setNotice(m); setVersion((v) => v + 1); reload() }} />}
    </>
  )
}
