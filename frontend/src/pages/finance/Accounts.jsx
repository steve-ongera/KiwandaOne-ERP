import { useEffect, useMemo, useState } from 'react'
import { useAuth } from '../../App.jsx'
import {
  Alert, ConfirmDialog, Field, Modal, PageHeader, SearchInput, StatCard, fmtDate, todayISO, useDebounce, yearStartISO,
} from '../../components/ui.jsx'
import { accountsAPI, errorMessage, formatKES, normalizeList, reportsAPI } from '../../services/api.js'

const TYPES = [
  { value: 'ASSET', label: 'Assets', normal: 'debit', hint: 'What the business owns or is owed' },
  { value: 'LIABILITY', label: 'Liabilities', normal: 'credit', hint: 'What the business owes' },
  { value: 'EQUITY', label: 'Equity', normal: 'credit', hint: 'Owners’ capital and retained profit' },
  { value: 'INCOME', label: 'Income', normal: 'credit', hint: 'Sales and other revenue' },
  { value: 'EXPENSE', label: 'Expenses', normal: 'debit', hint: 'Cost of sales and running costs' },
]
const WRITE_ROLES = ['ACCOUNTANT']

/** Balance shown in its natural direction (assets/expenses positive on the debit side, others on the credit side). */
const natural = (type, debit, credit) => (TYPES.find((t) => t.value === type)?.normal === 'debit' ? debit - credit : credit - debit)

// ── Create / edit account ──────────────────────────────────
function AccountForm({ account, accounts, onClose, onSaved }) {
  const [form, setForm] = useState({
    code: account?.code || '', name: account?.name || '', account_type: account?.account_type || 'ASSET',
    parent: account?.parent || '', description: account?.description || '', is_active: account?.is_active ?? true,
  })
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const parents = accounts.filter((a) => a.account_type === form.account_type && a.id !== account?.id)
  const lockType = Boolean(account?.is_system)

  const submit = async () => {
    setError('')
    const e = {}
    if (!/^\d{3,10}$/.test(form.code.trim())) e.code = 'Use 3–10 digits, e.g. 6100.'
    if (!form.name.trim()) e.name = 'Enter the account name.'
    setErrors(e)
    if (Object.keys(e).length) return
    setBusy(true)
    try {
      const body = { ...form, code: form.code.trim(), name: form.name.trim(), parent: form.parent || null }
      account ? await accountsAPI.patch(account.id, body) : await accountsAPI.create(body)
      onSaved(account ? 'Account updated.' : 'Account created.')
    } catch (err) { setError(errorMessage(err)) } finally { setBusy(false) }
  }

  return (
    <Modal title={account ? `Edit ${account.code}` : 'New account'} onClose={onClose}
      footer={<>
        <button className="btn btn-secondary" onClick={onClose}>Cancel</button>
        <button className="btn btn-primary" onClick={submit} disabled={busy}>{busy ? 'Saving…' : 'Save account'}</button>
      </>}>
      {error && <Alert>{error}</Alert>}
      {account?.is_system && <Alert type="info">This account is used by automatic postings. You can rename it, but its code and type are fixed.</Alert>}
      <div className="form-grid" style={{ marginTop: 12 }}>
        <Field label="Code" required error={errors.code}><input className="input" value={form.code} onChange={set('code')} disabled={lockType} inputMode="numeric" /></Field>
        <Field label="Type" required>
          <select className="select" value={form.account_type} onChange={(e) => setForm({ ...form, account_type: e.target.value, parent: '' })} disabled={lockType}>
            {TYPES.map((t) => <option key={t.value} value={t.value}>{t.label.replace(/s$/, '')}</option>)}
          </select>
        </Field>
        <Field label="Account name" required error={errors.name} span={2}><input className="input" value={form.name} onChange={set('name')} /></Field>
        <Field label="Sub-account of" span={2}>
          <select className="select" value={form.parent} onChange={set('parent')}>
            <option value="">None (top level)</option>
            {parents.map((a) => <option key={a.id} value={a.id}>{a.code} — {a.name}</option>)}
          </select>
        </Field>
        <Field label="Description" span={2}><textarea className="textarea" value={form.description} onChange={set('description')} /></Field>
        <label style={{ display: 'flex', alignItems: 'center', gap: 8, gridColumn: 'span 2' }}>
          <input type="checkbox" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} /> Active (available for new entries)
        </label>
      </div>
    </Modal>
  )
}

// ── Ledger ─────────────────────────────────────────────────
function Ledger({ account, onClose }) {
  const [from, setFrom] = useState(yearStartISO())
  const [to, setTo] = useState(todayISO())
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    setData(null); setError('')
    accountsAPI.ledger(account.id, { start: from, end: to }).then(setData).catch((e) => setError(errorMessage(e)))
  }, [account.id, from, to])

  const totals = useMemo(() => (data?.rows || []).reduce((t, r) => ({ debit: t.debit + Number(r.debit), credit: t.credit + Number(r.credit) }), { debit: 0, credit: 0 }), [data])

  return (
    <Modal title={`${account.code} — ${account.name}`} subtitle="Account ledger" size="lg" onClose={onClose}>
      <div className="filters" style={{ marginBottom: 14 }}>
        <Field label="From"><input className="input" type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} /></Field>
        <Field label="To"><input className="input" type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} /></Field>
      </div>
      {error && <Alert>{error}</Alert>}
      {!data && !error && <div className="page-loading" style={{ minHeight: 120 }}><div className="spinner" /></div>}
      {data && (
        <div className="card table-wrap">
          <table className="table">
            <thead><tr><th>Date</th><th>Entry</th><th>Description</th><th className="right">Debit</th><th className="right">Credit</th><th className="right">Running balance</th></tr></thead>
            <tbody>
              {data.rows.length === 0 && <tr><td colSpan={6} className="table-empty">No postings to this account in the period.</td></tr>}
              {data.rows.map((r, i) => (
                <tr key={i}>
                  <td>{fmtDate(r.date)}</td><td className="num">{r.entry_number}</td><td>{r.description}</td>
                  <td className="right num">{Number(r.debit) ? formatKES(r.debit) : ''}</td>
                  <td className="right num">{Number(r.credit) ? formatKES(r.credit) : ''}</td>
                  <td className="right num">{formatKES(r.balance)}</td>
                </tr>
              ))}
              {data.rows.length > 0 && (
                <tr style={{ fontWeight: 700 }}>
                  <td colSpan={3}>Period totals</td>
                  <td className="right num">{formatKES(totals.debit)}</td><td className="right num">{formatKES(totals.credit)}</td><td />
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
      <p className="muted" style={{ fontSize: 'var(--fs-xs)', marginBottom: 0 }}>Running balance is debits minus credits. Opening balances are not carried in — the first row starts from zero.</p>
    </Modal>
  )
}

// ── Page ───────────────────────────────────────────────────
export default function Accounts() {
  const { hasRole, branch } = useAuth()
  const canWrite = hasRole(WRITE_ROLES)
  const [accounts, setAccounts] = useState([])
  const [balances, setBalances] = useState({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const debounced = useDebounce(search)
  const [showInactive, setShowInactive] = useState(false)
  const [editing, setEditing] = useState(null)
  const [ledger, setLedger] = useState(null)
  const [deleting, setDeleting] = useState(null)
  const [notice, setNotice] = useState('')
  const [deleteError, setDeleteError] = useState('')

  const load = async () => {
    setLoading(true); setError('')
    try {
      const [accs, tb] = await Promise.all([accountsAPI.all(), reportsAPI.trialBalance({ start: yearStartISO(), end: todayISO() })])
      setAccounts(accs)
      const map = {}
      normalizeList(tb.rows).forEach((r) => { map[r.account__code] = { debit: Number(r.debit), credit: Number(r.credit) } })
      setBalances(map)
    } catch (e) { setError(errorMessage(e)) } finally { setLoading(false) }
  }
  useEffect(() => { load() }, [branch])

  const balanceOf = (a) => { const b = balances[a.code] || { debit: 0, credit: 0 }; return natural(a.account_type, b.debit, b.credit) }

  const typeTotals = useMemo(() => Object.fromEntries(TYPES.map((t) => [t.value, accounts.filter((a) => a.account_type === t.value).reduce((s, a) => s + balanceOf(a), 0)])), [accounts, balances])

  const visible = useMemo(() => {
    const q = debounced.trim().toLowerCase()
    return accounts.filter((a) => (showInactive || a.is_active) && (!q || a.code.includes(q) || a.name.toLowerCase().includes(q)))
  }, [accounts, debounced, showInactive])

  // Parents first, children indented beneath them
  const ordered = (type) => {
    const list = visible.filter((a) => a.account_type === type)
    const ids = new Set(list.map((a) => a.id))
    const roots = list.filter((a) => !a.parent || !ids.has(a.parent))
    return roots.flatMap((r) => [{ ...r, depth: 0 }, ...list.filter((c) => c.parent === r.id).map((c) => ({ ...c, depth: 1 }))])
  }

  const remove = async () => {
    setDeleteError('')
    try { await accountsAPI.remove(deleting.id); setNotice(`Account ${deleting.code} deleted.`); setDeleting(null); load() }
    catch (e) { setDeleteError(errorMessage(e)) }
  }

  return (
    <>
      <PageHeader title="Chart of accounts" subtitle={`Balances are year to date (${new Date().getFullYear()}). Click an account to see its ledger.`}>
        {canWrite && <button className="btn btn-primary" onClick={() => setEditing('new')}><i className="bi bi-plus-lg" /> New account</button>}
      </PageHeader>

      <div className="kpi-grid" style={{ marginBottom: 16 }}>
        {TYPES.map((t) => <StatCard key={t.value} label={t.label} value={formatKES(typeTotals[t.value] || 0)} sub={t.hint} />)}
      </div>

      {notice && <Alert type="success" onClose={() => setNotice('')}>{notice}</Alert>}
      {error && <Alert>{error}</Alert>}

      <div className="card">
        <div className="toolbar">
          <SearchInput value={search} onChange={setSearch} placeholder="Search by code or name" />
          <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 'var(--fs-sm)' }}>
            <input type="checkbox" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} /> Show inactive
          </label>
        </div>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Code</th><th>Account</th><th className="right">Debits</th><th className="right">Credits</th><th className="right">Balance</th><th /></tr></thead>
            <tbody>
              {loading && <tr><td colSpan={6} className="table-empty"><div className="spinner" style={{ margin: '0 auto' }} /></td></tr>}
              {!loading && !visible.length && <tr><td colSpan={6} className="table-empty">No accounts match.</td></tr>}
              {!loading && TYPES.map((t) => {
                const rows = ordered(t.value)
                if (!rows.length) return null
                return [
                  <tr className="type-head" key={`h-${t.value}`}><td colSpan={6}>{t.label}</td></tr>,
                  ...rows.map((a) => {
                    const b = balances[a.code] || { debit: 0, credit: 0 }
                    return (
                      <tr key={a.id} className="clickable tree-row" onClick={() => setLedger(a)} style={{ opacity: a.is_active ? 1 : 0.55 }}>
                        <td className="num">{a.code}</td>
                        <td style={{ paddingLeft: 14 + a.depth * 22 }}>
                          {a.depth > 0 && <i className="bi bi-arrow-return-right muted" style={{ marginRight: 6 }} />}{a.name}
                          {a.is_system && <span className="badge" style={{ marginLeft: 8 }} title="Used by automatic postings">System</span>}
                          {!a.is_active && <span className="badge" style={{ marginLeft: 8 }}>Inactive</span>}
                        </td>
                        <td className="right num">{b.debit ? formatKES(b.debit) : ''}</td>
                        <td className="right num">{b.credit ? formatKES(b.credit) : ''}</td>
                        <td className="right num"><strong>{formatKES(balanceOf(a))}</strong></td>
                        <td onClick={(e) => e.stopPropagation()}>
                          {canWrite && (
                            <div className="row-actions">
                              <button className="icon-btn" title="Edit" onClick={() => setEditing(a)}><i className="bi bi-pencil" /></button>
                              {!a.is_system && <button className="icon-btn" title="Delete" onClick={() => { setDeleting(a); setDeleteError('') }}><i className="bi bi-trash" /></button>}
                            </div>
                          )}
                        </td>
                      </tr>
                    )
                  }),
                ]
              })}
            </tbody>
          </table>
        </div>
      </div>

      {editing && <AccountForm account={editing === 'new' ? null : editing} accounts={accounts} onClose={() => setEditing(null)}
        onSaved={(m) => { setEditing(null); setNotice(m); load() }} />}
      {ledger && <Ledger account={ledger} onClose={() => setLedger(null)} />}
      {deleting && (
        <ConfirmDialog title="Delete account" tone="danger" confirmLabel="Delete" message={`Delete ${deleting.code} — ${deleting.name}? Accounts with postings can’t be deleted; mark them inactive instead.`}
          onConfirm={remove} onClose={() => setDeleting(null)}>
          {deleteError && <div style={{ marginTop: 12 }}><Alert>{deleteError}</Alert></div>}
        </ConfirmDialog>
      )}
    </>
  )
}
