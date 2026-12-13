import { useEffect, useState } from 'react'
import { useAuth } from '../../App.jsx'
import MpesaStkPanel from '../../components/MpesaStkPanel.jsx'
import {
  Alert, Field, Modal, PageHeader, Pagination, SearchInput, StatCard, StatusBadge, TableState,
  escapeHtml, fmtDate, printDocument, todayISO, useDebounce, usePagedList,
} from '../../components/ui.jsx'
import { errorMessage, formatKES, formatNumber, invoicesAPI, normalizeList, paymentsAPI, reportsAPI } from '../../services/api.js'

const STATUS_FILTERS = [
  { value: '', label: 'All invoices' },
  { value: 'UNPAID', label: 'Unpaid' },
  { value: 'PARTIAL', label: 'Partially paid' },
  { value: 'PAID', label: 'Paid' },
  { value: 'VOID', label: 'Void' },
]
const FINANCE_ROLES = ['ACCOUNTANT']
const COLLECT_ROLES = ['ACCOUNTANT', 'SALES_MANAGER', 'SALES_REP']

const METHODS = [
  { value: 'CASH', label: 'Cash', icon: 'bi-cash' },
  { value: 'MPESA', label: 'M-Pesa', icon: 'bi-phone' },
  { value: 'BANK', label: 'Bank', icon: 'bi-bank' },
  { value: 'CHEQUE', label: 'Cheque', icon: 'bi-card-text' },
]

function daysOverdue(inv) {
  if (!inv.is_overdue) return 0
  return Math.floor((new Date(todayISO()) - new Date(inv.due_date)) / 86400000)
}

// ── Invoice detail ─────────────────────────────────────────
function InvoiceDetail({ invoiceId, onClose, onChanged, canEdit, canCollect, onCollect }) {
  const [inv, setInv] = useState(null)
  const [payments, setPayments] = useState([])
  const [error, setError] = useState('')
  const [etims, setEtims] = useState('')
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)

  const load = async () => {
    try {
      const [i, p] = await Promise.all([invoicesAPI.get(invoiceId), paymentsAPI.list({ invoice: invoiceId, page_size: 50 })])
      setInv(i)
      setEtims(i.etims_invoice_number || '')
      setPayments(normalizeList(p))
    } catch (e) { setError(errorMessage(e)) }
  }
  useEffect(() => { load() }, [invoiceId])

  const saveEtims = async () => {
    setSaving(true); setSaved(false)
    try {
      await invoicesAPI.patch(inv.id, { etims_invoice_number: etims.trim(), etims_status: etims.trim() ? 'SUBMITTED' : 'PENDING' })
      setSaved(true)
      await load()
      onChanged()
    } catch (e) { setError(errorMessage(e)) } finally { setSaving(false) }
  }

  const print = () => {
    const rows = (inv.items || []).map((it) => `<tr><td>${escapeHtml(it.product_name)}</td>
      <td class="r">${formatNumber(it.delivered_quantity || it.quantity, 2)}</td><td class="r">${formatKES(it.unit_price)}</td>
      <td class="r">${it.discount_percent}%</td><td class="r">${formatKES(it.line_total)}</td></tr>`).join('')
    printDocument(`Invoice ${inv.invoice_number}`, `
      <div class="head"><div><div class="brand">Kiwanda<span>One</span></div><div class="muted">${escapeHtml(inv.branch_name)}</div></div>
        <div style="text-align:right"><h1>TAX INVOICE</h1><div>${escapeHtml(inv.invoice_number)}</div>
        ${inv.etims_invoice_number ? `<div class="muted">eTIMS: ${escapeHtml(inv.etims_invoice_number)}</div>` : ''}</div></div>
      <div class="meta"><div><strong>Bill to</strong><br>${escapeHtml(inv.customer_name)}<br>${escapeHtml(inv.customer_code)}
        ${inv.customer_kra_pin ? `<br>PIN: ${escapeHtml(inv.customer_kra_pin)}` : ''}</div>
        <div>Issued: ${fmtDate(inv.issue_date)}<br>Due: ${fmtDate(inv.due_date)}<br>Order: ${escapeHtml(inv.order_number || '—')}</div></div>
      <table><thead><tr><th>Item</th><th class="r">Qty</th><th class="r">Unit price</th><th class="r">Disc.</th><th class="r">Amount (incl. VAT)</th></tr></thead>
      <tbody>${rows}</tbody></table>
      <table style="width:320px;margin-left:auto"><tr><td>Subtotal</td><td class="r">${formatKES(inv.subtotal)}</td></tr>
      <tr><td>Discount</td><td class="r">-${formatKES(inv.discount_amount)}</td></tr><tr><td>VAT (16%)</td><td class="r">${formatKES(inv.vat_amount)}</td></tr>
      <tr class="tot"><td>Total</td><td class="r">${formatKES(inv.total)}</td></tr>
      <tr><td>Paid</td><td class="r">${formatKES(inv.amount_paid)}</td></tr><tr class="tot"><td>Balance due</td><td class="r">${formatKES(inv.balance)}</td></tr></table>
      <div class="foot">Thank you for your business. Pay by M-Pesa or bank transfer quoting ${escapeHtml(inv.invoice_number)}.</div>`)
  }

  return (
    <Modal title={inv ? `Invoice ${inv.invoice_number}` : 'Invoice'} subtitle={inv?.customer_name} size="lg" onClose={onClose}
      footer={inv && (
        <>
          <button className="btn btn-secondary" onClick={print}><i className="bi bi-printer" /> Print</button>
          {canCollect && inv.balance > 0 && inv.status !== 'VOID' && (
            <button className="btn btn-primary" onClick={() => onCollect(inv)}><i className="bi bi-cash-coin" /> Collect payment</button>
          )}
        </>
      )}>
      {error && <Alert>{error}</Alert>}
      {!inv ? <div className="page-loading"><div className="spinner" /></div> : (
        <>
          <div className="detail-grid">
            <div><div className="k">Status</div><div className="v"><StatusBadge status={inv.is_overdue ? 'OVERDUE' : inv.status} label={inv.is_overdue ? `Overdue ${daysOverdue(inv)}d` : undefined} /></div></div>
            <div><div className="k">Issued</div><div className="v">{fmtDate(inv.issue_date)}</div></div>
            <div><div className="k">Due</div><div className="v">{fmtDate(inv.due_date)}</div></div>
            <div><div className="k">Sales order</div><div className="v">{inv.order_number || '—'}</div></div>
            <div><div className="k">Branch</div><div className="v">{inv.branch_name}</div></div>
            <div><div className="k">Customer PIN</div><div className="v">{inv.customer_kra_pin || '—'}</div></div>
          </div>

          <div className="table-wrap card" style={{ marginBottom: 16 }}>
            <table className="table">
              <thead><tr><th>Product</th><th className="right">Delivered</th><th className="right">Unit price</th><th className="right">Disc.</th><th className="right">VAT</th><th className="right">Line total</th></tr></thead>
              <tbody>
                {(inv.items || []).filter((it) => Number(it.delivered_quantity) > 0).map((it) => (
                  <tr key={it.id}>
                    <td>{it.product_name}<div className="muted" style={{ fontSize: 'var(--fs-xs)' }}>{it.product_sku}</div></td>
                    <td className="right num">{formatNumber(it.delivered_quantity, 2)} {it.uom}</td>
                    <td className="right num">{formatKES(it.unit_price)}</td>
                    <td className="right num">{it.discount_percent}%</td>
                    <td className="right num">{formatKES(it.vat_amount)}</td>
                    <td className="right num">{formatKES(it.line_total)}</td>
                  </tr>
                ))}
                {!(inv.items || []).length && <tr><td colSpan={6} className="table-empty">This invoice has no order lines.</td></tr>}
              </tbody>
            </table>
          </div>

          <div className="totals" style={{ marginBottom: 20 }}>
            <div><span>Subtotal</span><span className="num">{formatKES(inv.subtotal)}</span></div>
            <div><span>Discount</span><span className="num">− {formatKES(inv.discount_amount)}</span></div>
            <div><span>VAT</span><span className="num">{formatKES(inv.vat_amount)}</span></div>
            <div className="grand"><span>Total</span><span className="num">{formatKES(inv.total)}</span></div>
            <div><span>Paid</span><span className="num">{formatKES(inv.amount_paid)}</span></div>
            <div className="grand"><span>Balance due</span><span className="num" style={{ color: inv.balance > 0 ? 'var(--red)' : 'var(--green)' }}>{formatKES(inv.balance)}</span></div>
          </div>

          <h4 style={{ marginBottom: 8 }}>Payments against this invoice</h4>
          <div className="table-wrap card" style={{ marginBottom: 16 }}>
            <table className="table">
              <thead><tr><th>Receipt</th><th>Date</th><th>Method</th><th>Reference</th><th className="right">Amount</th></tr></thead>
              <tbody>
                {payments.length === 0 ? <tr><td colSpan={5} className="table-empty">No payments linked directly to this invoice. Payments made without picking an invoice are allocated to the oldest invoices first.</td></tr>
                  : payments.map((p) => (
                    <tr key={p.id}><td className="num">{p.receipt_number}</td><td>{fmtDate(p.payment_date)}</td><td>{p.method_display}</td>
                      <td>{p.mpesa_receipt || p.reference || '—'}</td><td className="right num">{formatKES(p.amount)}</td></tr>
                  ))}
              </tbody>
            </table>
          </div>

          {canEdit && (
            <div className="card card-body" style={{ background: 'var(--surface-2)' }}>
              <strong style={{ display: 'block', marginBottom: 8 }}>KRA eTIMS</strong>
              <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }}>
                <Field label="eTIMS invoice number" hint={`Status: ${inv.etims_status}`}>
                  <input className="input" style={{ minWidth: 260 }} value={etims} onChange={(e) => { setEtims(e.target.value); setSaved(false) }} placeholder="Control unit invoice number" />
                </Field>
                <button className="btn btn-secondary" onClick={saveEtims} disabled={saving}>{saving ? 'Saving…' : 'Save'}</button>
                {saved && <span style={{ color: 'var(--green)', fontSize: 'var(--fs-sm)' }}><i className="bi bi-check2" /> Saved</span>}
              </div>
            </div>
          )}
        </>
      )}
    </Modal>
  )
}

// ── Collect payment ────────────────────────────────────────
function CollectPayment({ invoice, branchId, onClose, onDone }) {
  const [method, setMethod] = useState('CASH')
  const [amount, setAmount] = useState(String(invoice.balance))
  const [reference, setReference] = useState('')
  const [date, setDate] = useState(todayISO())
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async () => {
    setError('')
    const value = Number(amount)
    if (!(value > 0)) return setError('Enter an amount greater than zero.')
    if (value > Number(invoice.balance)) return setError(`Amount is more than the balance of ${formatKES(invoice.balance)}.`)
    if (method !== 'CASH' && !reference.trim()) return setError('Enter the bank slip, cheque or transaction reference.')
    setBusy(true)
    try {
      await paymentsAPI.create({ customer: invoice.customer, invoice: invoice.id, branch: invoice.branch, amount: value, method, reference: reference.trim(), payment_date: date })
      onDone()
    } catch (e) { setError(errorMessage(e)) } finally { setBusy(false) }
  }

  const customer = { id: invoice.customer, business_name: invoice.customer_name, phone: '' }
  return (
    <Modal title="Collect payment" subtitle={`${invoice.invoice_number} · balance ${formatKES(invoice.balance)}`} onClose={onClose}
      footer={method !== 'MPESA' && (
        <>
          <button className="btn btn-secondary" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" onClick={submit} disabled={busy}>{busy ? 'Saving…' : 'Record payment'}</button>
        </>
      )}>
      <div style={{ display: 'grid', gap: 16 }}>
        <Field label="Payment method">
          <div className="method-grid">
            {METHODS.map((m) => (
              <button type="button" key={m.value} className={`method-option${method === m.value ? ' active' : ''}`} onClick={() => { setMethod(m.value); setError('') }}>
                <i className={`bi ${m.icon}`} />{m.label}
              </button>
            ))}
          </div>
        </Field>
        {method === 'MPESA' ? (
          <MpesaStkPanel customer={customer} invoice={invoice} defaultAmount={invoice.balance} onSuccess={() => onDone(false)} onCancel={onClose} />
        ) : (
          <>
            {error && <Alert>{error}</Alert>}
            <div className="form-grid">
              <Field label="Amount (KES)" required><input className="input" type="number" min="0" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
              <Field label="Payment date"><input className="input" type="date" max={todayISO()} value={date} onChange={(e) => setDate(e.target.value)} /></Field>
              {method !== 'CASH' && (
                <Field label={method === 'CHEQUE' ? 'Cheque number' : 'Bank reference'} required span={2}>
                  <input className="input" value={reference} onChange={(e) => setReference(e.target.value)} />
                </Field>
              )}
            </div>
          </>
        )}
      </div>
    </Modal>
  )
}

// ── Page ───────────────────────────────────────────────────
export default function Invoices() {
  const { hasRole, branch } = useAuth()
  const [status, setStatus] = useState('')
  const [overdueOnly, setOverdueOnly] = useState(false)
  const [search, setSearch] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const debouncedSearch = useDebounce(search)
  const [openId, setOpenId] = useState(null)
  const [collecting, setCollecting] = useState(null)
  const [notice, setNotice] = useState('')
  const [summary, setSummary] = useState(null)

  const canEdit = hasRole(FINANCE_ROLES)
  const canCollect = hasRole(COLLECT_ROLES)

  const { rows, count, page, setPage, loading, error, reload } = usePagedList(
    (p) => invoicesAPI.list(p),
    { status, overdue: overdueOnly ? 'true' : '', search: debouncedSearch, issue_date__gte: from, issue_date__lte: to, ordering: '-issue_date' },
    [branch]
  )

  const loadSummary = () => reportsAPI.arAging().then(setSummary).catch(() => setSummary(null))
  useEffect(() => { loadSummary() }, [branch])

  const refresh = () => { reload(); loadSummary() }
  const t = summary?.totals

  return (
    <>
      <PageHeader title="Invoices" subtitle="Raised automatically when a delivery is completed. Collect payment, print or record the eTIMS number.">
        <button className="btn btn-secondary" onClick={() => { setOverdueOnly(true); setStatus('') }}><i className="bi bi-exclamation-triangle" /> Show overdue</button>
      </PageHeader>

      <div className="kpi-grid" style={{ marginBottom: 16 }}>
        <StatCard label="Outstanding" value={formatKES(t?.total)} sub={`${summary?.rows?.length ?? 0} customers owe`} />
        <StatCard label="Not yet due" value={formatKES(t?.current)} />
        <StatCard label="Overdue 1–30 days" value={formatKES(t?.d1_30)} tone={Number(t?.d1_30) ? 'warn' : ''} />
        <StatCard label="Overdue 31+ days" value={formatKES(Number(t?.d31_60 || 0) + Number(t?.d61_90 || 0) + Number(t?.d90_plus || 0))}
          tone={Number(t?.d31_60 || 0) + Number(t?.d61_90 || 0) + Number(t?.d90_plus || 0) ? 'alert' : ''} />
      </div>

      {notice && <Alert type="success" onClose={() => setNotice('')}>{notice}</Alert>}

      <div className="card">
        <div className="toolbar">
          <SearchInput value={search} onChange={setSearch} placeholder="Invoice no., customer or eTIMS no." />
          <div className="filters">
            <select className="select" value={status} onChange={(e) => { setStatus(e.target.value); setOverdueOnly(false) }} aria-label="Status">
              {STATUS_FILTERS.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
            </select>
            <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 'var(--fs-sm)' }}>
              <input type="checkbox" checked={overdueOnly} onChange={(e) => setOverdueOnly(e.target.checked)} /> Overdue only
            </label>
            <input className="input" type="date" value={from} onChange={(e) => setFrom(e.target.value)} aria-label="From date" title="Issued from" />
            <input className="input" type="date" value={to} onChange={(e) => setTo(e.target.value)} aria-label="To date" title="Issued to" />
            {(from || to || status || overdueOnly || search) && (
              <button className="btn btn-ghost btn-sm" onClick={() => { setFrom(''); setTo(''); setStatus(''); setOverdueOnly(false); setSearch('') }}>Clear</button>
            )}
          </div>
        </div>

        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr><th>Invoice</th><th>Customer</th><th>Issued</th><th>Due</th><th className="right">Total</th><th className="right">Balance</th><th>Status</th><th /></tr>
            </thead>
            <tbody>
              <TableState loading={loading} error={error} empty={!rows.length} colSpan={8} emptyText="No invoices match these filters." />
              {!loading && rows.map((inv) => (
                <tr key={inv.id} className="clickable" onClick={() => setOpenId(inv.id)}>
                  <td className="num"><strong>{inv.invoice_number}</strong>{inv.etims_invoice_number && <div className="muted" style={{ fontSize: 'var(--fs-xs)' }}>eTIMS {inv.etims_invoice_number}</div>}</td>
                  <td>{inv.customer_name}<div className="muted" style={{ fontSize: 'var(--fs-xs)' }}>{inv.customer_code}</div></td>
                  <td>{fmtDate(inv.issue_date)}</td>
                  <td>{fmtDate(inv.due_date)}</td>
                  <td className="right num">{formatKES(inv.total)}</td>
                  <td className="right num" style={{ color: Number(inv.balance) > 0 ? 'var(--text)' : 'var(--text-3)' }}>{formatKES(inv.balance)}</td>
                  <td><StatusBadge status={inv.is_overdue ? 'OVERDUE' : inv.status} label={inv.is_overdue ? `Overdue ${daysOverdue(inv)}d` : undefined} /></td>
                  <td onClick={(e) => e.stopPropagation()}>
                    <div className="row-actions">
                      {canCollect && Number(inv.balance) > 0 && inv.status !== 'VOID' && (
                        <button className="btn btn-secondary btn-sm" onClick={() => setCollecting(inv)}>Collect</button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Pagination page={page} count={count} onPage={setPage} />
      </div>

      {openId && (
        <InvoiceDetail invoiceId={openId} canEdit={canEdit} canCollect={canCollect} onChanged={refresh}
          onClose={() => setOpenId(null)} onCollect={(inv) => { setOpenId(null); setCollecting(inv) }} />
      )}
      {collecting && (
        <CollectPayment invoice={collecting} onClose={() => { setCollecting(null); refresh() }}
          onDone={(close = true) => { refresh(); setNotice(`Payment recorded for ${collecting.invoice_number}.`); if (close) setCollecting(null) }} />
      )}
    </>
  )
}
