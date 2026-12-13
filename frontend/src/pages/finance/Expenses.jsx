import { useEffect, useState } from 'react'
import { useAuth } from '../../App.jsx'
import {
  Alert, ConfirmDialog, Field, Modal, PageHeader, Pagination, SearchInput, StatCard, StatusBadge, TableState,
  fmtDate, monthStartISO, todayISO, useDebounce, useOptions, usePagedList,
} from '../../components/ui.jsx'
import {
  accountsAPI, branchesAPI, errorMessage, expenseCategoriesAPI, expensesAPI, formatKES, normalizeList,
} from '../../services/api.js'

const TABS = [
  { value: '', label: 'All' },
  { value: 'PENDING', label: 'Awaiting approval' },
  { value: 'APPROVED', label: 'Approved, unpaid' },
  { value: 'PAID', label: 'Paid' },
  { value: 'REJECTED', label: 'Rejected' },
]
const METHODS = [['CASH', 'Cash'], ['MPESA', 'M-Pesa'], ['BANK', 'Bank transfer'], ['CHEQUE', 'Cheque']]
const SUBMIT_ROLES = ['ACCOUNTANT', 'DISTRIBUTION_MANAGER', 'PRODUCTION_MANAGER', 'WAREHOUSE_MANAGER']
const APPROVE_ROLES = ['GENERAL_MANAGER', 'ACCOUNTANT']
const PAY_ROLES = ['ACCOUNTANT']

const blank = (user) => ({
  branch: user?.branch || '', category: '', payee: '', description: '', amount: '', vat_amount: '0',
  expense_date: todayISO(), payment_method: 'CASH', reference: '',
})

// ── Create / edit ──────────────────────────────────────────
function ExpenseForm({ expense, categories, branches, user, onClose, onSaved }) {
  const [form, setForm] = useState(() => (expense ? {
    branch: expense.branch, category: expense.category, payee: expense.payee, description: expense.description,
    amount: expense.amount, vat_amount: expense.vat_amount, expense_date: expense.expense_date,
    payment_method: expense.payment_method, reference: expense.reference,
  } : blank(user)))
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const lockBranch = Boolean(user?.branch) && user.role !== 'ADMIN' && user.role !== 'GENERAL_MANAGER'

  const validate = () => {
    const e = {}
    if (!form.branch) e.branch = 'Choose a branch.'
    if (!form.category) e.category = 'Choose a category.'
    if (!form.payee.trim()) e.payee = 'Who was paid?'
    if (!form.description.trim()) e.description = 'Describe what this was for.'
    if (!(Number(form.amount) > 0)) e.amount = 'Enter the amount paid.'
    if (Number(form.vat_amount) < 0 || Number(form.vat_amount) > Number(form.amount)) e.vat_amount = 'VAT must be between 0 and the amount.'
    setErrors(e)
    return !Object.keys(e).length
  }

  const submit = async () => {
    setError('')
    if (!validate()) return
    setBusy(true)
    try {
      const body = { ...form, amount: Number(form.amount), vat_amount: Number(form.vat_amount || 0) }
      expense ? await expensesAPI.patch(expense.id, body) : await expensesAPI.create(body)
      onSaved(expense ? 'Expense updated.' : 'Expense submitted for approval.')
    } catch (err) { setError(errorMessage(err)) } finally { setBusy(false) }
  }

  return (
    <Modal title={expense ? `Edit ${expense.expense_number}` : 'New expense'} size="lg" onClose={onClose}
      footer={<>
        <button className="btn btn-secondary" onClick={onClose}>Cancel</button>
        <button className="btn btn-primary" onClick={submit} disabled={busy}>{busy ? 'Saving…' : expense ? 'Save changes' : 'Submit expense'}</button>
      </>}>
      {error && <Alert>{error}</Alert>}
      <div className="form-grid" style={{ marginTop: error ? 12 : 0 }}>
        <Field label="Branch" required error={errors.branch}>
          <select className="select" value={form.branch} onChange={set('branch')} disabled={lockBranch}>
            <option value="">Select branch…</option>
            {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
        </Field>
        <Field label="Category" required error={errors.category}>
          <select className="select" value={form.category} onChange={set('category')}>
            <option value="">Select category…</option>
            {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </Field>
        <Field label="Paid to" required error={errors.payee}><input className="input" value={form.payee} onChange={set('payee')} placeholder="Supplier, person or company" /></Field>
        <Field label="Date" required><input className="input" type="date" max={todayISO()} value={form.expense_date} onChange={set('expense_date')} /></Field>
        <Field label="Amount paid, VAT included (KES)" required error={errors.amount}>
          <input className="input" type="number" min="0" step="0.01" value={form.amount} onChange={set('amount')} />
        </Field>
        <Field label="Of which VAT (KES)" error={errors.vat_amount} hint="Only VAT you can claim back (with a valid eTIMS invoice).">
          <input className="input" type="number" min="0" step="0.01" value={form.vat_amount} onChange={set('vat_amount')} />
        </Field>
        <Field label="Paid by"><select className="select" value={form.payment_method} onChange={set('payment_method')}>
          {METHODS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
        <Field label="Receipt / reference"><input className="input" value={form.reference} onChange={set('reference')} /></Field>
        <Field label="What was it for?" required error={errors.description} span={2}>
          <textarea className="textarea" value={form.description} onChange={set('description')} />
        </Field>
      </div>
    </Modal>
  )
}

// ── Category manager ───────────────────────────────────────
function CategoryManager({ onClose, onChanged }) {
  const accounts = useOptions(() => accountsAPI.list({ account_type: 'EXPENSE', page_size: 200 }))
  const [cats, setCats] = useState([])
  const [name, setName] = useState('')
  const [account, setAccount] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const load = () => expenseCategoriesAPI.all().then(setCats).catch((e) => setError(errorMessage(e)))
  useEffect(() => { load() }, [])

  const add = async () => {
    setError('')
    if (!name.trim() || !account) return setError('Give the category a name and choose the ledger account it posts to.')
    setBusy(true)
    try { await expenseCategoriesAPI.create({ name: name.trim(), account }); setName(''); setAccount(''); await load(); onChanged() }
    catch (e) { setError(errorMessage(e)) } finally { setBusy(false) }
  }
  const remove = async (c) => {
    if (!confirm(`Delete “${c.name}”? Existing expenses keep their category.`)) return
    try { await expenseCategoriesAPI.remove(c.id); await load(); onChanged() } catch (e) { setError(errorMessage(e)) }
  }

  return (
    <Modal title="Expense categories" subtitle="Each category posts to a ledger account" onClose={onClose}>
      {error && <Alert>{error}</Alert>}
      <div className="card table-wrap" style={{ margin: '12px 0' }}>
        <table className="table">
          <thead><tr><th>Category</th><th>Posts to</th><th /></tr></thead>
          <tbody>
            {cats.length === 0 && <tr><td colSpan={3} className="table-empty">No categories yet. Add fuel, repairs, utilities, wages…</td></tr>}
            {cats.map((c) => (
              <tr key={c.id}><td>{c.name}</td><td>{c.account_name}</td>
                <td><div className="row-actions"><button className="icon-btn" onClick={() => remove(c)} aria-label={`Delete ${c.name}`}><i className="bi bi-trash" /></button></div></td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="form-grid">
        <Field label="New category"><input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Fuel & lubricants" /></Field>
        <Field label="Ledger account">
          <select className="select" value={account} onChange={(e) => setAccount(e.target.value)}>
            <option value="">Select expense account…</option>
            {accounts.map((a) => <option key={a.id} value={a.id}>{a.code} — {a.name}</option>)}
          </select>
        </Field>
      </div>
      <div style={{ marginTop: 12, textAlign: 'right' }}><button className="btn btn-primary" onClick={add} disabled={busy}>Add category</button></div>
    </Modal>
  )
}

// ── Page ───────────────────────────────────────────────────
export default function Expenses() {
  const { user, hasRole, branch } = useAuth()
  const [tab, setTab] = useState('')
  const [search, setSearch] = useState('')
  const [category, setCategory] = useState('')
  const [from, setFrom] = useState(monthStartISO())
  const [to, setTo] = useState(todayISO())
  const debounced = useDebounce(search)
  const [editing, setEditing] = useState(null)      // null | 'new' | expense
  const [confirm, setConfirm] = useState(null)      // {action, expense}
  const [managing, setManaging] = useState(false)
  const [notice, setNotice] = useState('')
  const [actionError, setActionError] = useState('')
  const [busy, setBusy] = useState(false)
  const [catVersion, setCatVersion] = useState(0)
  const [stats, setStats] = useState({ pending: 0, pendingAmt: 0, approvedAmt: 0, paidAmt: 0 })

  const categories = useOptions(() => expenseCategoriesAPI.all(), [catVersion])
  const branches = useOptions(() => branchesAPI.all({ branch: '' }), [])

  const canSubmit = hasRole(SUBMIT_ROLES)
  const canApprove = hasRole(APPROVE_ROLES)
  const canPay = hasRole(PAY_ROLES)

  const { rows, count, page, setPage, loading, error, reload } = usePagedList(
    (p) => expensesAPI.list(p),
    { status: tab, search: debounced, category, expense_date__gte: from, expense_date__lte: to, ordering: '-expense_date' },
    [branch]
  )

  const loadStats = () => expensesAPI.list({ expense_date__gte: from, expense_date__lte: to, page_size: 1000 }).then((d) => {
    const s = { pending: 0, pendingAmt: 0, approvedAmt: 0, paidAmt: 0 }
    normalizeList(d).forEach((x) => {
      const a = Number(x.amount)
      if (x.status === 'PENDING') { s.pending += 1; s.pendingAmt += a }
      if (x.status === 'APPROVED') s.approvedAmt += a
      if (x.status === 'PAID') s.paidAmt += a
    })
    setStats(s)
  }).catch(() => {})
  useEffect(() => { loadStats() }, [from, to, branch, count])

  const run = async () => {
    const { action, expense } = confirm
    setBusy(true); setActionError('')
    try {
      if (action === 'delete') await expensesAPI.remove(expense.id)
      else await expensesAPI[action](expense.id)
      setNotice({ approve: 'Expense approved.', reject: 'Expense rejected.', pay: 'Expense paid and posted to the ledger.', delete: 'Expense deleted.' }[action])
      setConfirm(null); reload(); loadStats()
    } catch (e) { setActionError(errorMessage(e)) } finally { setBusy(false) }
  }

  const copy = {
    approve: ['Approve expense', 'Approve', 'primary'], reject: ['Reject expense', 'Reject', 'danger'],
    pay: ['Pay expense', 'Pay and post', 'primary'], delete: ['Delete expense', 'Delete', 'danger'],
  }

  return (
    <>
      <PageHeader title="Expenses" subtitle="Record spending, approve it, then pay — each paid expense posts to the ledger.">
        {canPay && <button className="btn btn-secondary" onClick={() => setManaging(true)}><i className="bi bi-tags" /> Categories</button>}
        {canSubmit && <button className="btn btn-primary" onClick={() => setEditing('new')}><i className="bi bi-plus-lg" /> New expense</button>}
      </PageHeader>

      <div className="kpi-grid" style={{ marginBottom: 16 }}>
        <StatCard label="Awaiting approval" value={stats.pending} tone={stats.pending ? 'warn' : ''} sub={formatKES(stats.pendingAmt)} />
        <StatCard label="Approved, not yet paid" value={formatKES(stats.approvedAmt)} />
        <StatCard label="Paid in period" value={formatKES(stats.paidAmt)} />
      </div>

      {notice && <Alert type="success" onClose={() => setNotice('')}>{notice}</Alert>}

      <div className="card">
        <div className="tabs" style={{ padding: '0 12px', marginBottom: 0 }}>
          {TABS.map((t) => <button key={t.value} className={`tab${tab === t.value ? ' active' : ''}`} onClick={() => setTab(t.value)}>{t.label}</button>)}
        </div>
        <div className="toolbar">
          <SearchInput value={search} onChange={setSearch} placeholder="Expense no., payee or description" />
          <div className="filters">
            <select className="select" value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Category">
              <option value="">All categories</option>
              {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
            <input className="input" type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} aria-label="From" />
            <input className="input" type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} aria-label="To" />
          </div>
        </div>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Expense</th><th>Date</th><th>Category</th><th>Paid to</th><th className="right">Amount</th><th>Status</th><th /></tr></thead>
            <tbody>
              <TableState loading={loading} error={error} empty={!rows.length} colSpan={7} emptyText="No expenses in this period." />
              {!loading && rows.map((x) => (
                <tr key={x.id}>
                  <td className="num"><strong>{x.expense_number}</strong><div className="muted" style={{ fontSize: 'var(--fs-xs)' }}>{x.branch_name}</div></td>
                  <td>{fmtDate(x.expense_date)}</td>
                  <td>{x.category_name}</td>
                  <td>{x.payee}<div className="muted" style={{ fontSize: 'var(--fs-xs)', maxWidth: 260, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{x.description}</div></td>
                  <td className="right num">{formatKES(x.amount)}</td>
                  <td><StatusBadge status={x.status} label={x.status === 'PENDING' ? 'Awaiting approval' : undefined} />
                    {x.approved_by_name && <div className="muted" style={{ fontSize: 'var(--fs-xs)' }}>{x.approved_by_name}</div>}</td>
                  <td>
                    <div className="row-actions">
                      {x.status === 'PENDING' && canApprove && <>
                        <button className="btn btn-primary btn-sm" onClick={() => setConfirm({ action: 'approve', expense: x })}>Approve</button>
                        <button className="btn btn-secondary btn-sm" onClick={() => setConfirm({ action: 'reject', expense: x })}>Reject</button>
                      </>}
                      {x.status === 'APPROVED' && canPay && <button className="btn btn-primary btn-sm" onClick={() => setConfirm({ action: 'pay', expense: x })}>Pay</button>}
                      {x.status === 'PENDING' && canSubmit && <>
                        <button className="icon-btn" title="Edit" onClick={() => setEditing(x)}><i className="bi bi-pencil" /></button>
                        <button className="icon-btn" title="Delete" onClick={() => setConfirm({ action: 'delete', expense: x })}><i className="bi bi-trash" /></button>
                      </>}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Pagination page={page} count={count} onPage={setPage} />
      </div>

      {editing && (
        <ExpenseForm expense={editing === 'new' ? null : editing} categories={categories} branches={branches} user={user}
          onClose={() => setEditing(null)} onSaved={(m) => { setEditing(null); setNotice(m); reload(); loadStats() }} />
      )}
      {managing && <CategoryManager onClose={() => setManaging(false)} onChanged={() => setCatVersion((v) => v + 1)} />}
      {confirm && (
        <ConfirmDialog title={copy[confirm.action][0]} confirmLabel={copy[confirm.action][1]} tone={copy[confirm.action][2]} busy={busy}
          message={`${confirm.expense.expense_number} · ${confirm.expense.payee} · ${formatKES(confirm.expense.amount)}`}
          onConfirm={run} onClose={() => { setConfirm(null); setActionError('') }}>
          {confirm.action === 'pay' && <p className="muted" style={{ marginBottom: 0 }}>This credits {confirm.expense.payment_method === 'CASH' ? 'Cash' : confirm.expense.payment_method === 'MPESA' ? 'M-Pesa' : 'Bank'} and debits the category’s ledger account.</p>}
          {actionError && <div style={{ marginTop: 12 }}><Alert>{actionError}</Alert></div>}
        </ConfirmDialog>
      )}
    </>
  )
}
