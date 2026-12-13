import { useEffect, useMemo, useState } from 'react'
import { useAuth } from '../../App.jsx'
import MpesaStkPanel from '../../components/MpesaStkPanel.jsx'
import {
  Alert, Field, Modal, PageHeader, Pagination, SearchInput, SearchSelect, StatCard, StatusBadge, TableState,
  escapeHtml, fmtDate, monthStartISO, printDocument, todayISO, useDebounce, usePagedList,
} from '../../components/ui.jsx'
import { customersAPI, errorMessage, formatKES, invoicesAPI, normalizeList, paymentsAPI } from '../../services/api.js'

const METHODS = [
  { value: 'CASH', label: 'Cash', icon: 'bi-cash' },
  { value: 'MPESA', label: 'M-Pesa', icon: 'bi-phone' },
  { value: 'BANK', label: 'Bank', icon: 'bi-bank' },
  { value: 'CHEQUE', label: 'Cheque', icon: 'bi-card-text' },
]
const METHOD_ICON = Object.fromEntries(METHODS.map((m) => [m.value, m.icon]))
const CAN_RECEIVE = ['ACCOUNTANT', 'SALES_REP', 'DRIVER']

// ── Receipt detail ─────────────────────────────────────────
function ReceiptDetail({ payment, onClose }) {
  const print = () => {
    const allocations = (payment.allocations || []).map((a) => `<tr><td>${escapeHtml(a.invoice_number)}</td><td class="r">${formatKES(a.amount)}</td></tr>`).join('')
    printDocument(`Receipt ${payment.receipt_number}`, `
      <div class="head"><div><div class="brand">Kiwanda<span>One</span></div><div class="muted">${escapeHtml(payment.branch_name)}</div></div>
        <div style="text-align:right"><h1>PAYMENT RECEIPT</h1><div>${escapeHtml(payment.receipt_number)}</div></div></div>
      <div class="meta"><div><strong>Received from</strong><br>${escapeHtml(payment.customer_name)}</div>
        <div>Date: ${fmtDate(payment.payment_date)}<br>Method: ${escapeHtml(payment.method_display)}<br>
        Reference: ${escapeHtml(payment.mpesa_receipt || payment.reference || '—')}</div></div>
      <h2>Applied to</h2><table><thead><tr><th>Invoice</th><th class="r">Amount</th></tr></thead>
      <tbody>${allocations || '<tr><td colspan="2">Held on account</td></tr>'}</tbody>
      <tr class="tot"><td>Total received</td><td class="r">${formatKES(payment.amount)}</td></tr></table>
      <div class="foot">Received by ${escapeHtml(payment.received_by_name || '—')}. Thank you.</div>`)
  }
  return (
    <Modal title={`Receipt ${payment.receipt_number}`} subtitle={payment.customer_name} onClose={onClose}
      footer={<button className="btn btn-secondary" onClick={print}><i className="bi bi-printer" /> Print receipt</button>}>
      <div className="detail-grid">
        <div><div className="k">Amount</div><div className="v num" style={{ fontSize: '1.4rem' }}>{formatKES(payment.amount)}</div></div>
        <div><div className="k">Status</div><div className="v"><StatusBadge status={payment.status} /></div></div>
        <div><div className="k">Date</div><div className="v">{fmtDate(payment.payment_date)}</div></div>
        <div><div className="k">Method</div><div className="v"><i className={`bi ${METHOD_ICON[payment.method]}`} /> {payment.method_display}</div></div>
        <div><div className="k">Reference</div><div className="v">{payment.mpesa_receipt || payment.reference || '—'}</div></div>
        <div><div className="k">Phone</div><div className="v">{payment.phone || '—'}</div></div>
        <div><div className="k">Branch</div><div className="v">{payment.branch_name}</div></div>
        <div><div className="k">Received by</div><div className="v">{payment.received_by_name || '—'}</div></div>
      </div>
      <h4 style={{ marginBottom: 8 }}>Allocation</h4>
      <div className="card table-wrap">
        <table className="table">
          <thead><tr><th>Invoice</th><th className="right">Amount applied</th></tr></thead>
          <tbody>
            {(payment.allocations || []).length === 0
              ? <tr><td colSpan={2} className="table-empty">Not applied to an invoice — held as customer credit.</td></tr>
              : payment.allocations.map((a) => <tr key={a.invoice_number}><td className="num">{a.invoice_number}</td><td className="right num">{formatKES(a.amount)}</td></tr>)}
          </tbody>
        </table>
      </div>
      {payment.notes && <p className="muted" style={{ marginTop: 12 }}>{payment.notes}</p>}
    </Modal>
  )
}

// ── New receipt ────────────────────────────────────────────
function NewReceipt({ onClose, onSaved }) {
  const [customer, setCustomer] = useState(null)
  const [invoices, setInvoices] = useState([])
  const [invoiceId, setInvoiceId] = useState('')
  const [method, setMethod] = useState('CASH')
  const [amount, setAmount] = useState('')
  const [reference, setReference] = useState('')
  const [date, setDate] = useState(todayISO())
  const [notes, setNotes] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    setInvoices([]); setInvoiceId('')
    if (!customer) return
    invoicesAPI.list({ customer: customer.id, page_size: 100, ordering: 'issue_date' })
      .then((d) => setInvoices(normalizeList(d).filter((i) => ['UNPAID', 'PARTIAL'].includes(i.status))))
      .catch(() => setInvoices([]))
  }, [customer])

  const selected = invoices.find((i) => i.id === invoiceId)
  const totalOwed = useMemo(() => invoices.reduce((sum, i) => sum + Number(i.balance), 0), [invoices])

  const pickInvoice = (id) => {
    setInvoiceId(id)
    const inv = invoices.find((i) => i.id === id)
    setAmount(inv ? String(inv.balance) : '')
  }

  const submit = async () => {
    setError('')
    if (!customer) return setError('Choose the customer who paid.')
    const value = Number(amount)
    if (!(value > 0)) return setError('Enter an amount greater than zero.')
    if (selected && value > Number(selected.balance)) return setError(`That is more than ${selected.invoice_number}’s balance of ${formatKES(selected.balance)}.`)
    if (!selected && value > totalOwed + 0.001 && !confirm(`This is ${formatKES(value - totalOwed)} more than the customer owes. The extra is kept as credit. Continue?`)) return
    if ((method === 'BANK' || method === 'CHEQUE') && !reference.trim()) return setError('Enter the bank slip or cheque reference.')
    setBusy(true)
    try {
      await paymentsAPI.create({
        customer: customer.id, invoice: invoiceId || null, branch: customer.branch, amount: value, method,
        reference: reference.trim(), payment_date: date, notes: notes.trim(),
      })
      onSaved('Receipt recorded.')
    } catch (e) { setError(errorMessage(e)) } finally { setBusy(false) }
  }

  return (
    <Modal title="Record a receipt" onClose={onClose} size="lg"
      footer={method !== 'MPESA' && (
        <>
          <button className="btn btn-secondary" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" onClick={submit} disabled={busy}>{busy ? 'Saving…' : 'Save receipt'}</button>
        </>
      )}>
      <div style={{ display: 'grid', gap: 16 }}>
        <Field label="Customer" required>
          <SearchSelect value={customer} onChange={setCustomer} placeholder="Search customer by name, code or phone"
            fetcher={(q) => customersAPI.list({ search: q, page_size: 15 })}
            getLabel={(c) => c.business_name} getSub={(c) => `${c.customer_code} · owes ${formatKES(c.current_balance)}`} />
        </Field>

        {customer && (
          <Field label="Apply to invoice" hint={invoices.length ? `${invoices.length} open invoice(s), ${formatKES(totalOwed)} owed. Leave blank to clear the oldest first.` : 'This customer has no open invoices.'}>
            <select className="select" value={invoiceId} onChange={(e) => pickInvoice(e.target.value)}>
              <option value="">Oldest invoices first</option>
              {invoices.map((i) => <option key={i.id} value={i.id}>{i.invoice_number} · due {fmtDate(i.due_date)} · balance {formatKES(i.balance)}</option>)}
            </select>
          </Field>
        )}

        <Field label="Payment method">
          <div className="method-grid">
            {METHODS.map((m) => (
              <button type="button" key={m.value} className={`method-option${method === m.value ? ' active' : ''}`} onClick={() => { setMethod(m.value); setError('') }}>
                <i className={`bi ${m.icon}`} />{m.label}
              </button>
            ))}
          </div>
        </Field>

        {error && <Alert>{error}</Alert>}

        {method === 'MPESA' ? (
          customer
            ? <MpesaStkPanel key={`${customer.id}-${invoiceId}`} customer={customer} invoice={selected} defaultAmount={amount || selected?.balance}
                onSuccess={() => {}} onCancel={() => onSaved('M-Pesa payment finished.')} />
            : <Alert type="info">Choose a customer to send an M-Pesa prompt.</Alert>
        ) : (
          <div className="form-grid">
            <Field label="Amount (KES)" required><input className="input" type="number" min="0" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
            <Field label="Payment date"><input className="input" type="date" max={todayISO()} value={date} onChange={(e) => setDate(e.target.value)} /></Field>
            {method !== 'CASH' && (
              <Field label={method === 'CHEQUE' ? 'Cheque number' : 'Bank reference'} required span={2}>
                <input className="input" value={reference} onChange={(e) => setReference(e.target.value)} />
              </Field>
            )}
            <Field label="Notes" span={2}><input className="input" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Optional" /></Field>
          </div>
        )}
      </div>
    </Modal>
  )
}

// ── Page ───────────────────────────────────────────────────
export default function Payments() {
  const { hasRole, branch } = useAuth()
  const [search, setSearch] = useState('')
  const [method, setMethod] = useState('')
  const [from, setFrom] = useState(monthStartISO())
  const [to, setTo] = useState(todayISO())
  const debounced = useDebounce(search)
  const [open, setOpen] = useState(null)
  const [creating, setCreating] = useState(false)
  const [notice, setNotice] = useState('')
  const [totals, setTotals] = useState({ all: 0, today: 0, byMethod: {} })

  const filters = { search: debounced, method, payment_date__gte: from, payment_date__lte: to, status: 'CONFIRMED', ordering: '-payment_date' }
  const { rows, count, page, setPage, loading, error, reload } = usePagedList((p) => paymentsAPI.list(p), filters, [branch])

  // Totals for the whole filtered period, not just the visible page
  useEffect(() => {
    const { search: s, method: m, payment_date__gte: a, payment_date__lte: b } = filters
    paymentsAPI.list({ search: s, method: m, payment_date__gte: a, payment_date__lte: b, status: 'CONFIRMED', page_size: 1000 })
      .then((d) => {
        const list = normalizeList(d)
        const byMethod = {}
        let all = 0, today = 0
        list.forEach((p) => {
          const amt = Number(p.amount)
          all += amt
          if (p.payment_date === todayISO()) today += amt
          byMethod[p.method] = (byMethod[p.method] || 0) + amt
        })
        setTotals({ all, today, byMethod })
      }).catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debounced, method, from, to, branch, count])

  return (
    <>
      <PageHeader title="Receipts" subtitle="Money received from customers — cash, M-Pesa, bank and cheque.">
        {hasRole(CAN_RECEIVE) && <button className="btn btn-primary" onClick={() => setCreating(true)}><i className="bi bi-plus-lg" /> New receipt</button>}
      </PageHeader>

      <div className="kpi-grid" style={{ marginBottom: 16 }}>
        <StatCard label="Received in period" value={formatKES(totals.all)} sub={`${count} receipt${count === 1 ? '' : 's'}`} />
        <StatCard label="Received today" value={formatKES(totals.today)} />
        {METHODS.map((m) => (
          <StatCard key={m.value} label={m.label} value={formatKES(totals.byMethod[m.value] || 0)} />
        ))}
      </div>

      {notice && <Alert type="success" onClose={() => setNotice('')}>{notice}</Alert>}

      <div className="card">
        <div className="toolbar">
          <SearchInput value={search} onChange={setSearch} placeholder="Receipt, customer, M-Pesa code…" />
          <div className="filters">
            <select className="select" value={method} onChange={(e) => setMethod(e.target.value)} aria-label="Method">
              <option value="">All methods</option>
              {METHODS.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
            </select>
            <input className="input" type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} aria-label="From" />
            <input className="input" type="date" value={to} min={from} max={todayISO()} onChange={(e) => setTo(e.target.value)} aria-label="To" />
          </div>
        </div>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Receipt</th><th>Date</th><th>Customer</th><th>Applied to</th><th>Method</th><th>Reference</th><th className="right">Amount</th></tr></thead>
            <tbody>
              <TableState loading={loading} error={error} empty={!rows.length} colSpan={7} emptyText="No receipts in this period." />
              {!loading && rows.map((p) => (
                <tr key={p.id} className="clickable" onClick={() => setOpen(p)}>
                  <td className="num"><strong>{p.receipt_number}</strong></td>
                  <td>{fmtDate(p.payment_date)}</td>
                  <td>{p.customer_name}</td>
                  <td>{(p.allocations || []).length ? p.allocations.map((a) => a.invoice_number).join(', ') : <span className="muted">On account</span>}</td>
                  <td><i className={`bi ${METHOD_ICON[p.method]}`} /> {p.method_display}</td>
                  <td>{p.mpesa_receipt || p.reference || '—'}</td>
                  <td className="right num">{formatKES(p.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Pagination page={page} count={count} onPage={setPage} />
      </div>

      {open && <ReceiptDetail payment={open} onClose={() => setOpen(null)} />}
      {creating && <NewReceipt onClose={() => setCreating(false)} onSaved={(msg) => { setCreating(false); setNotice(msg); reload() }} />}
    </>
  )
}
