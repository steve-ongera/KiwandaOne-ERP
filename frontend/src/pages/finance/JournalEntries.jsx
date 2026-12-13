import { useEffect, useMemo, useState } from 'react'
import { useAuth } from '../../App.jsx'
import {
  Alert, ConfirmDialog, Field, Modal, PageHeader, Pagination, SearchInput, StatCard, StatusBadge, TableState,
  fmtDate, monthStartISO, todayISO, useDebounce, useOptions, usePagedList,
} from '../../components/ui.jsx'
import { accountsAPI, branchesAPI, errorMessage, formatKES, journalEntriesAPI } from '../../services/api.js'

const TABS = [
  { value: '', label: 'All entries' }, { value: 'DRAFT', label: 'Drafts' },
  { value: 'POSTED', label: 'Posted' }, { value: 'REVERSED', label: 'Reversed' },
]
const REF_LABELS = {
  Invoice: 'Invoice', Payment: 'Customer receipt', GRN: 'Goods received', ProductionOrder: 'Production', DeliveryTrip: 'Dispatch / returns',
  StockAdjustment: 'Stock adjustment', StockTransfer: 'Stock transfer', Expense: 'Expense', SupplierBill: 'Supplier bill', SupplierPayment: 'Supplier payment',
}
const WRITE_ROLES = ['ACCOUNTANT']
let lineKey = 0
const newLine = () => ({ key: ++lineKey, account: '', debit: '', credit: '', description: '' })

const sum = (lines, field) => lines.reduce((t, l) => t + (Number(l[field]) || 0), 0)
const round2 = (n) => Math.round(n * 100) / 100

// ── One editable line (module level so inputs keep focus) ──
function LineRow({ line, accounts, canRemove, onChange, onRemove, onBalance, difference }) {
  const set = (field) => (e) => {
    const value = e.target.value
    // A line is either a debit or a credit, never both
    if (field === 'debit' && value) onChange({ ...line, debit: value, credit: '' })
    else if (field === 'credit' && value) onChange({ ...line, credit: value, debit: '' })
    else onChange({ ...line, [field]: value })
  }
  return (
    <tr>
      <td style={{ minWidth: 240 }}>
        <select className="select" value={line.account} onChange={set('account')} aria-label="Account">
          <option value="">Choose account…</option>
          {accounts.map((a) => <option key={a.id} value={a.id}>{a.code} — {a.name}</option>)}
        </select>
      </td>
      <td><input className="input right" type="number" min="0" step="0.01" value={line.debit} onChange={set('debit')} aria-label="Debit" placeholder="0.00" /></td>
      <td><input className="input right" type="number" min="0" step="0.01" value={line.credit} onChange={set('credit')} aria-label="Credit" placeholder="0.00" /></td>
      <td><input className="input" value={line.description} onChange={set('description')} aria-label="Line note" placeholder="Optional" /></td>
      <td style={{ whiteSpace: 'nowrap' }}>
        {difference !== 0 && !line.debit && !line.credit && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={onBalance} title="Fill the amount that balances the entry">Balance</button>
        )}
        <button type="button" className="icon-btn" onClick={onRemove} disabled={!canRemove} aria-label="Remove line"><i className="bi bi-x-lg" /></button>
      </td>
    </tr>
  )
}

// ── Create / edit a manual entry ───────────────────────────
function EntryForm({ entry, user, onClose, onSaved }) {
  const accounts = useOptions(() => accountsAPI.all({ is_active: true }), [])
  const branches = useOptions(() => branchesAPI.all({ branch: '' }), [])
  const [head, setHead] = useState({
    date: entry?.date || todayISO(), description: entry?.description || '', branch: entry?.branch || user?.branch || '',
    reference_no: entry?.reference_no || '',
  })
  const [lines, setLines] = useState(() => entry?.items?.length
    ? entry.items.map((l) => ({ key: ++lineKey, account: l.account, debit: Number(l.debit) ? l.debit : '', credit: Number(l.credit) ? l.credit : '', description: l.description }))
    : [newLine(), newLine()])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const debit = round2(sum(lines, 'debit'))
  const credit = round2(sum(lines, 'credit'))
  const difference = round2(debit - credit)
  const balanced = debit > 0 && difference === 0

  const updateLine = (key, next) => setLines((ls) => ls.map((l) => (l.key === key ? next : l)))
  const balanceLine = (key) => setLines((ls) => ls.map((l) => (l.key !== key ? l
    : difference > 0 ? { ...l, credit: String(difference), debit: '' } : { ...l, debit: String(-difference), credit: '' })))

  const save = async (postAfter) => {
    setError('')
    if (!head.description.trim()) return setError('Describe what this entry is for.')
    const used = lines.filter((l) => l.account || l.debit || l.credit)
    if (used.some((l) => !l.account)) return setError('Every line with an amount needs an account.')
    if (used.length < 2) return setError('A journal entry needs at least two lines.')
    if (postAfter && !balanced) return setError(`Debits and credits must match before posting (difference ${formatKES(Math.abs(difference))}).`)
    setBusy(true)
    try {
      const body = {
        ...head, branch: head.branch || null,
        items: used.map((l) => ({ account: l.account, debit: Number(l.debit) || 0, credit: Number(l.credit) || 0, description: l.description })),
      }
      const saved = entry ? await journalEntriesAPI.patch(entry.id, body) : await journalEntriesAPI.create(body)
      if (postAfter) await journalEntriesAPI.post(saved.id)
      onSaved(postAfter ? `Entry ${saved.entry_number} posted.` : `Draft ${saved.entry_number} saved.`)
    } catch (e) { setError(errorMessage(e)) } finally { setBusy(false) }
  }

  const lockBranch = Boolean(user?.branch) && !['ADMIN', 'GENERAL_MANAGER'].includes(user.role)

  return (
    <Modal title={entry ? `Edit ${entry.entry_number}` : 'New journal entry'} subtitle="Manual adjustments, accruals and corrections" size="lg" onClose={onClose}
      footer={<>
        <button className="btn btn-secondary" onClick={onClose}>Cancel</button>
        <button className="btn btn-secondary" onClick={() => save(false)} disabled={busy}>Save draft</button>
        <button className="btn btn-primary" onClick={() => save(true)} disabled={busy || !balanced}>{busy ? 'Saving…' : 'Post entry'}</button>
      </>}>
      {error && <Alert>{error}</Alert>}
      <div className="form-grid" style={{ margin: '12px 0 16px' }}>
        <Field label="Date" required><input className="input" type="date" value={head.date} onChange={(e) => setHead({ ...head, date: e.target.value })} /></Field>
        <Field label="Branch">
          <select className="select" value={head.branch} onChange={(e) => setHead({ ...head, branch: e.target.value })} disabled={lockBranch}>
            <option value="">Head office / all</option>
            {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
        </Field>
        <Field label="Reference"><input className="input" value={head.reference_no} onChange={(e) => setHead({ ...head, reference_no: e.target.value })} placeholder="e.g. Month-end accrual" /></Field>
        <Field label="Description" required span={3}><input className="input" value={head.description} onChange={(e) => setHead({ ...head, description: e.target.value })} /></Field>
      </div>

      <div className="card table-wrap">
        <table className="table lines-table">
          <thead><tr><th>Account</th><th className="right" style={{ width: 140 }}>Debit</th><th className="right" style={{ width: 140 }}>Credit</th><th>Note</th><th /></tr></thead>
          <tbody>
            {lines.map((l) => (
              <LineRow key={l.key} line={l} accounts={accounts} canRemove={lines.length > 2} difference={difference}
                onChange={(next) => updateLine(l.key, next)} onRemove={() => setLines((ls) => ls.filter((x) => x.key !== l.key))} onBalance={() => balanceLine(l.key)} />
            ))}
          </tbody>
        </table>
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginTop: 8 }}>
        <button className="btn btn-ghost btn-sm" onClick={() => setLines((ls) => [...ls, newLine()])}><i className="bi bi-plus-lg" /> Add line</button>
        <div className="balance-bar">
          <span>Debit <strong className="num">{formatKES(debit)}</strong></span>
          <span>Credit <strong className="num">{formatKES(credit)}</strong></span>
          {balanced ? <span className="ok"><i className="bi bi-check-circle" /> Balanced</span>
            : <span className="bad">Out by {formatKES(Math.abs(difference))}</span>}
        </div>
      </div>
    </Modal>
  )
}

// ── Detail ─────────────────────────────────────────────────
function EntryDetail({ id, canWrite, onClose, onEdit, onChanged }) {
  const [entry, setEntry] = useState(null)
  const [error, setError] = useState('')
  const [confirm, setConfirm] = useState(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => { journalEntriesAPI.get(id).then(setEntry).catch((e) => setError(errorMessage(e))) }, [id])

  const run = async () => {
    setBusy(true); setError('')
    try {
      if (confirm === 'post') { await journalEntriesAPI.post(id); onChanged(`Entry ${entry.entry_number} posted.`) }
      else { await journalEntriesAPI.remove(id); onChanged('Draft deleted.') }
    } catch (e) { setError(errorMessage(e)); setConfirm(null) } finally { setBusy(false) }
  }

  const draft = entry?.status === 'DRAFT'
  return (
    <>
      <Modal title={entry ? `Journal ${entry.entry_number}` : 'Journal entry'} subtitle={entry?.description} size="lg" onClose={onClose}
        footer={entry && canWrite && draft && <>
          <button className="btn btn-ghost" onClick={() => setConfirm('delete')}><i className="bi bi-trash" /> Delete draft</button>
          <button className="btn btn-secondary" onClick={() => onEdit(entry)}><i className="bi bi-pencil" /> Edit</button>
          <button className="btn btn-primary" onClick={() => setConfirm('post')}>Post entry</button>
        </>}>
        {error && <Alert>{error}</Alert>}
        {!entry && !error && <div className="page-loading"><div className="spinner" /></div>}
        {entry && (
          <>
            <div className="detail-grid">
              <div><div className="k">Status</div><div className="v"><StatusBadge status={entry.status} /></div></div>
              <div><div className="k">Date</div><div className="v">{fmtDate(entry.date)}</div></div>
              <div><div className="k">Source</div><div className="v">{entry.is_automatic ? (REF_LABELS[entry.reference_type] || 'System') : 'Manual entry'}</div></div>
              <div><div className="k">Reference</div><div className="v">{entry.reference_no || '—'}</div></div>
              <div><div className="k">Branch</div><div className="v">{entry.branch_name || 'All / head office'}</div></div>
              <div><div className="k">Created by</div><div className="v">{entry.created_by_name || 'System'}</div></div>
            </div>
            <div className="card table-wrap">
              <table className="table">
                <thead><tr><th>Account</th><th>Note</th><th className="right">Debit</th><th className="right">Credit</th></tr></thead>
                <tbody>
                  {entry.items.map((l) => (
                    <tr key={l.id}>
                      <td><span className="num">{l.account_code}</span> {l.account_name}</td>
                      <td className="muted">{l.description || '—'}</td>
                      <td className="right num">{Number(l.debit) ? formatKES(l.debit) : ''}</td>
                      <td className="right num">{Number(l.credit) ? formatKES(l.credit) : ''}</td>
                    </tr>
                  ))}
                  <tr style={{ fontWeight: 700 }}>
                    <td colSpan={2}>Total</td>
                    <td className="right num">{formatKES(sum(entry.items, 'debit'))}</td>
                    <td className="right num">{formatKES(sum(entry.items, 'credit'))}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </>
        )}
      </Modal>
      {confirm && (
        <ConfirmDialog title={confirm === 'post' ? 'Post this entry?' : 'Delete this draft?'} tone={confirm === 'post' ? 'primary' : 'danger'}
          confirmLabel={confirm === 'post' ? 'Post' : 'Delete'} busy={busy} onConfirm={run} onClose={() => setConfirm(null)}
          message={confirm === 'post' ? 'Once posted, an entry cannot be edited. Correct mistakes with a new entry.' : 'The draft will be removed.'} />
      )}
    </>
  )
}

// ── Page ───────────────────────────────────────────────────
export default function JournalEntries() {
  const { user, hasRole, branch } = useAuth()
  const canWrite = hasRole(WRITE_ROLES)
  const [tab, setTab] = useState('')
  const [source, setSource] = useState('')
  const [search, setSearch] = useState('')
  const [from, setFrom] = useState(monthStartISO())
  const [to, setTo] = useState(todayISO())
  const debounced = useDebounce(search)
  const [openId, setOpenId] = useState(null)
  const [editing, setEditing] = useState(null)
  const [notice, setNotice] = useState('')

  const { rows, count, page, setPage, loading, error, reload } = usePagedList(
    (p) => journalEntriesAPI.list(p),
    { status: tab, is_automatic: source, search: debounced, date__gte: from, date__lte: to, ordering: '-date' },
    [branch]
  )
  const draftCount = useMemo(() => rows.filter((r) => r.status === 'DRAFT').length, [rows])
  const pageValue = useMemo(() => rows.reduce((t, r) => t + Number(r.total_debit || 0), 0), [rows])

  const edit = async (summary) => {
    // The list view is lightweight; load the full entry (with lines) before editing
    try { setEditing(await journalEntriesAPI.get(summary.id)); setOpenId(null) } catch (e) { setNotice(errorMessage(e)) }
  }
  const saved = (msg) => { setEditing(null); setOpenId(null); setNotice(msg); reload() }

  return (
    <>
      <PageHeader title="Journal entries" subtitle="Every transaction in the system posts a balanced entry automatically. Add manual entries for accruals and corrections.">
        {canWrite && <button className="btn btn-primary" onClick={() => setEditing('new')}><i className="bi bi-plus-lg" /> New entry</button>}
      </PageHeader>

      <div className="kpi-grid" style={{ marginBottom: 16 }}>
        <StatCard label="Entries in period" value={count} />
        <StatCard label="Value on this page" value={formatKES(pageValue)} />
        <StatCard label="Drafts on this page" value={draftCount} tone={draftCount ? 'warn' : ''} sub="Not yet in the books" />
      </div>

      {notice && <Alert type={notice.includes('posted') || notice.includes('saved') || notice.includes('deleted') ? 'success' : 'danger'} onClose={() => setNotice('')}>{notice}</Alert>}

      <div className="card">
        <div className="tabs" style={{ padding: '0 12px', marginBottom: 0 }}>
          {TABS.map((t) => <button key={t.value} className={`tab${tab === t.value ? ' active' : ''}`} onClick={() => setTab(t.value)}>{t.label}</button>)}
        </div>
        <div className="toolbar">
          <SearchInput value={search} onChange={setSearch} placeholder="Entry no., description or reference" />
          <div className="filters">
            <select className="select" value={source} onChange={(e) => setSource(e.target.value)} aria-label="Source">
              <option value="">Manual and automatic</option>
              <option value="false">Manual only</option>
              <option value="true">Automatic only</option>
            </select>
            <input className="input" type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} aria-label="From" />
            <input className="input" type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} aria-label="To" />
          </div>
        </div>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Entry</th><th>Date</th><th>Description</th><th>Source</th><th className="right">Amount</th><th>Status</th></tr></thead>
            <tbody>
              <TableState loading={loading} error={error} empty={!rows.length} colSpan={6} emptyText="No journal entries in this period." />
              {!loading && rows.map((r) => (
                <tr key={r.id} className="clickable" onClick={() => setOpenId(r.id)}>
                  <td className="num"><strong>{r.entry_number}</strong></td>
                  <td>{fmtDate(r.date)}</td>
                  <td>{r.description}{r.reference_no && <div className="muted" style={{ fontSize: 'var(--fs-xs)' }}>{r.reference_no}</div>}</td>
                  <td>{r.is_automatic ? <span className="badge badge-info">{REF_LABELS[r.reference_type] || 'System'}</span> : <span className="badge">Manual</span>}</td>
                  <td className="right num">{formatKES(r.total_debit)}</td>
                  <td><StatusBadge status={r.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Pagination page={page} count={count} onPage={setPage} />
      </div>

      {openId && <EntryDetail id={openId} canWrite={canWrite} onClose={() => setOpenId(null)} onEdit={edit} onChanged={saved} />}
      {editing && <EntryForm entry={editing === 'new' ? null : editing} user={user} onClose={() => setEditing(null)} onSaved={saved} />}
    </>
  )
}
