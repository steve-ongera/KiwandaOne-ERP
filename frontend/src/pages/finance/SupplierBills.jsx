import { useEffect, useMemo, useState } from 'react'
import { useAuth } from '../../App.jsx'
import SupplierPaymentForm from '../../components/SupplierPaymentForm.jsx'
import {
  Alert, Field, Modal, PageHeader, Pagination, SearchInput, SearchSelect, StatCard, StatusBadge, TableState,
  addDaysISO, fmtDate, todayISO, useDebounce, useOptions, usePagedList,
} from '../../components/ui.jsx'
import {
  accountsAPI, branchesAPI, errorMessage, formatKES, normalizeList, supplierBillsAPI, supplierPaymentsAPI, suppliersAPI,
} from '../../services/api.js'

const TABS = [
  { value: '', label: 'All bills' }, { value: 'UNPAID', label: 'Unpaid' },
  { value: 'PARTIAL', label: 'Partly paid' }, { value: 'PAID', label: 'Paid' },
]
const WRITE_ROLES = ['ACCOUNTANT']
const isOverdue = (b) => ['UNPAID', 'PARTIAL'].includes(b.status) && b.due_date < todayISO()

// ── New bill ───────────────────────────────────────────────
function NewBill({ user, onClose, onSaved }) {
  const branches = useOptions(() => branchesAPI.all({ branch: '' }), [])
  const accounts = useOptions(() => accountsAPI.list({ account_type: 'EXPENSE', page_size: 200 }), [])
  const [supplier, setSupplier] = useState(null)
  const [form, setForm] = useState({
    branch: user?.branch || '', supplier_invoice_no: '', bill_date: todayISO(), due_date: todayISO(),
    subtotal: '', vat_amount: '0', expense_account: '',
  })
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const total = (Number(form.subtotal) || 0) + (Number(form.vat_amount) || 0)

  const choose = (s) => {
    setSupplier(s)
    if (s) setForm((f) => ({ ...f, due_date: addDaysISO(f.bill_date, s.payment_terms_days || 0) }))
  }

  const submit = async () => {
    setError('')
    const e = {}
    if (!supplier) e.supplier = 'Choose the supplier.'
    if (!form.branch) e.branch = 'Choose a branch.'
    if (!(Number(form.subtotal) > 0)) e.subtotal = 'Enter the amount before VAT.'
    if (Number(form.vat_amount) < 0) e.vat_amount = 'VAT cannot be negative.'
    if (form.due_date < form.bill_date) e.due_date = 'Due date is before the bill date.'
    setErrors(e)
    if (Object.keys(e).length) return
    setBusy(true)
    try {
      await supplierBillsAPI.create({
        supplier: supplier.id, branch: form.branch, supplier_invoice_no: form.supplier_invoice_no.trim(),
        bill_date: form.bill_date, due_date: form.due_date, subtotal: Number(form.subtotal),
        vat_amount: Number(form.vat_amount || 0), expense_account: form.expense_account || undefined,
      })
      onSaved('Bill recorded and posted to payables.')
    } catch (err) { setError(errorMessage(err)) } finally { setBusy(false) }
  }

  return (
    <Modal title="Record a supplier bill" subtitle="For services, utilities, transport and other bills that did not come through a goods received note." size="lg" onClose={onClose}
      footer={<>
        <button className="btn btn-secondary" onClick={onClose}>Cancel</button>
        <button className="btn btn-primary" onClick={submit} disabled={busy}>{busy ? 'Saving…' : 'Post bill'}</button>
      </>}>
      {error && <Alert>{error}</Alert>}
      <div className="form-grid" style={{ marginTop: error ? 12 : 0 }}>
        <Field label="Supplier" required error={errors.supplier} span={2}>
          <SearchSelect value={supplier} onChange={choose} placeholder="Search suppliers"
            fetcher={(q) => suppliersAPI.list({ search: q, page_size: 15, is_active: true })}
            getLabel={(s) => s.name} getSub={(s) => `${s.code} · ${s.payment_terms_days}-day terms`} />
        </Field>
        <Field label="Branch" required error={errors.branch}>
          <select className="select" value={form.branch} onChange={set('branch')} disabled={Boolean(user?.branch) && !['ADMIN', 'GENERAL_MANAGER'].includes(user.role)}>
            <option value="">Select branch…</option>
            {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
        </Field>
        <Field label="Supplier’s invoice no."><input className="input" value={form.supplier_invoice_no} onChange={set('supplier_invoice_no')} /></Field>
        <Field label="Bill date"><input className="input" type="date" max={todayISO()} value={form.bill_date} onChange={set('bill_date')} /></Field>
        <Field label="Due date" error={errors.due_date}><input className="input" type="date" value={form.due_date} onChange={set('due_date')} /></Field>
        <Field label="Amount before VAT (KES)" required error={errors.subtotal}><input className="input" type="number" min="0" step="0.01" value={form.subtotal} onChange={set('subtotal')} /></Field>
        <Field label="VAT (KES)" error={errors.vat_amount}><input className="input" type="number" min="0" step="0.01" value={form.vat_amount} onChange={set('vat_amount')} /></Field>
        <Field label="Expense account" hint="Where the cost is booked. Defaults to Operating Expenses." span={2}>
          <select className="select" value={form.expense_account} onChange={set('expense_account')}>
            <option value="">6000 — Operating Expenses (default)</option>
            {accounts.map((a) => <option key={a.id} value={a.id}>{a.code} — {a.name}</option>)}
          </select>
        </Field>
      </div>
      <div className="totals" style={{ marginTop: 16 }}>
        <div className="grand"><span>Total payable</span><span className="num">{formatKES(total)}</span></div>
      </div>
    </Modal>
  )
}

// ── Bill detail ────────────────────────────────────────────
function BillDetail({ bill, canPay, onClose, onPaid }) {
  const [payments, setPayments] = useState([])
  const [paying, setPaying] = useState(false)
  useEffect(() => {
    supplierPaymentsAPI.list({ bill: bill.id, page_size: 50 }).then((d) => setPayments(normalizeList(d))).catch(() => setPayments([]))
  }, [bill.id, bill.amount_paid])

  return (
    <Modal title={`Bill ${bill.bill_number}`} subtitle={bill.supplier_name} onClose={onClose} size="lg">
      <div className="detail-grid">
        <div><div className="k">Status</div><div className="v"><StatusBadge status={isOverdue(bill) ? 'OVERDUE' : bill.status} /></div></div>
        <div><div className="k">Supplier invoice</div><div className="v">{bill.supplier_invoice_no || '—'}</div></div>
        <div><div className="k">Bill date</div><div className="v">{fmtDate(bill.bill_date)}</div></div>
        <div><div className="k">Due</div><div className="v">{fmtDate(bill.due_date)}</div></div>
        <div><div className="k">Purchase order</div><div className="v">{bill.po_number || '—'}</div></div>
        <div><div className="k">Goods received note</div><div className="v">{bill.grn_number || '—'}</div></div>
      </div>
      <div className="totals" style={{ marginBottom: 18 }}>
        <div><span>Before VAT</span><span className="num">{formatKES(bill.subtotal)}</span></div>
        <div><span>VAT</span><span className="num">{formatKES(bill.vat_amount)}</span></div>
        <div className="grand"><span>Total</span><span className="num">{formatKES(bill.total)}</span></div>
        <div><span>Paid</span><span className="num">{formatKES(bill.amount_paid)}</span></div>
        <div className="grand"><span>Balance</span><span className="num" style={{ color: Number(bill.balance) > 0 ? 'var(--red)' : 'var(--green)' }}>{formatKES(bill.balance)}</span></div>
      </div>

      <h4 style={{ marginBottom: 8 }}>Payments</h4>
      <div className="card table-wrap">
        <table className="table">
          <thead><tr><th>Payment</th><th>Date</th><th>Method</th><th>Reference</th><th className="right">Amount</th></tr></thead>
          <tbody>
            {payments.length === 0 && <tr><td colSpan={5} className="table-empty">No payments yet.</td></tr>}
            {payments.map((p) => <tr key={p.id}><td className="num">{p.payment_number}</td><td>{fmtDate(p.payment_date)}</td><td>{p.method}</td><td>{p.reference || '—'}</td><td className="right num">{formatKES(p.amount)}</td></tr>)}
          </tbody>
        </table>
      </div>

      {canPay && Number(bill.balance) > 0 && (
        <div style={{ marginTop: 16 }}>
          {paying ? (
            <div className="card card-body" style={{ background: 'var(--surface-2)' }}>
              <strong style={{ display: 'block', marginBottom: 10 }}>Pay this bill</strong>
              <SupplierPaymentForm supplier={{ id: bill.supplier, name: bill.supplier_name }} bill={bill} branch={bill.branch}
                onCancel={() => setPaying(false)} onSaved={() => { setPaying(false); onPaid() }} />
            </div>
          ) : <button className="btn btn-primary" onClick={() => setPaying(true)}><i className="bi bi-send-check" /> Pay this bill</button>}
        </div>
      )}
    </Modal>
  )
}

// ── Page ───────────────────────────────────────────────────
export default function SupplierBills() {
  const { user, hasRole, branch } = useAuth()
  const [tab, setTab] = useState('')
  const [overdueOnly, setOverdueOnly] = useState(false)
  const [search, setSearch] = useState('')
  const debounced = useDebounce(search)
  const [creating, setCreating] = useState(false)
  const [openId, setOpenId] = useState(null)
  const [notice, setNotice] = useState('')
  const [stats, setStats] = useState({ payable: 0, overdue: 0, overdueCount: 0, dueWeek: 0 })
  const canWrite = hasRole(WRITE_ROLES)

  const { rows, count, page, setPage, loading, error, reload } = usePagedList(
    (p) => supplierBillsAPI.list(p),
    { status: tab, overdue: overdueOnly ? 'true' : '', search: debounced, ordering: 'due_date' },
    [branch]
  )
  const openBill = useMemo(() => rows.find((b) => b.id === openId) || null, [rows, openId])

  const loadStats = () => supplierBillsAPI.list({ page_size: 1000 }).then((d) => {
    const s = { payable: 0, overdue: 0, overdueCount: 0, dueWeek: 0 }
    const week = addDaysISO(todayISO(), 7)
    normalizeList(d).filter((b) => ['UNPAID', 'PARTIAL'].includes(b.status)).forEach((b) => {
      const bal = Number(b.balance)
      s.payable += bal
      if (b.due_date < todayISO()) { s.overdue += bal; s.overdueCount += 1 }
      else if (b.due_date <= week) s.dueWeek += bal
    })
    setStats(s)
  }).catch(() => {})
  useEffect(() => { loadStats() }, [branch, count])

  const refresh = () => { reload(); loadStats() }

  return (
    <>
      <PageHeader title="Supplier bills" subtitle="What you owe suppliers. Bills from goods received notes appear here automatically.">
        {canWrite && <button className="btn btn-primary" onClick={() => setCreating(true)}><i className="bi bi-plus-lg" /> Record bill</button>}
      </PageHeader>

      <div className="kpi-grid" style={{ marginBottom: 16 }}>
        <StatCard label="Total payable" value={formatKES(stats.payable)} />
        <StatCard label="Overdue" value={formatKES(stats.overdue)} tone={stats.overdue ? 'alert' : ''} sub={`${stats.overdueCount} bill${stats.overdueCount === 1 ? '' : 's'}`} />
        <StatCard label="Due in the next 7 days" value={formatKES(stats.dueWeek)} tone={stats.dueWeek ? 'warn' : ''} />
      </div>

      {notice && <Alert type="success" onClose={() => setNotice('')}>{notice}</Alert>}

      <div className="card">
        <div className="tabs" style={{ padding: '0 12px', marginBottom: 0 }}>
          {TABS.map((t) => <button key={t.value} className={`tab${tab === t.value && !overdueOnly ? ' active' : ''}`} onClick={() => { setTab(t.value); setOverdueOnly(false) }}>{t.label}</button>)}
          <button className={`tab${overdueOnly ? ' active' : ''}`} onClick={() => { setOverdueOnly(true); setTab('') }}>Overdue</button>
        </div>
        <div className="toolbar"><SearchInput value={search} onChange={setSearch} placeholder="Bill no., supplier or supplier invoice" /></div>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Bill</th><th>Supplier</th><th>Bill date</th><th>Due</th><th className="right">Total</th><th className="right">Balance</th><th>Status</th></tr></thead>
            <tbody>
              <TableState loading={loading} error={error} empty={!rows.length} colSpan={7} emptyText="No bills found." />
              {!loading && rows.map((b) => (
                <tr key={b.id} className="clickable" onClick={() => setOpenId(b.id)}>
                  <td className="num"><strong>{b.bill_number}</strong>{b.supplier_invoice_no && <div className="muted" style={{ fontSize: 'var(--fs-xs)' }}>Inv {b.supplier_invoice_no}</div>}</td>
                  <td>{b.supplier_name}</td>
                  <td>{fmtDate(b.bill_date)}</td>
                  <td style={{ color: isOverdue(b) ? 'var(--red)' : undefined }}>{fmtDate(b.due_date)}</td>
                  <td className="right num">{formatKES(b.total)}</td>
                  <td className="right num">{formatKES(b.balance)}</td>
                  <td><StatusBadge status={isOverdue(b) ? 'OVERDUE' : b.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Pagination page={page} count={count} onPage={setPage} />
      </div>

      {creating && <NewBill user={user} onClose={() => setCreating(false)} onSaved={(m) => { setCreating(false); setNotice(m); refresh() }} />}
      {openBill && <BillDetail bill={openBill} canPay={canWrite} onClose={() => setOpenId(null)} onPaid={() => { setNotice('Payment recorded.'); refresh() }} />}
    </>
  )
}
