import { useEffect, useMemo, useState } from 'react'
import { Alert, Field, fmtDate, todayISO } from './ui.jsx'
import { errorMessage, formatKES, normalizeList, supplierBillsAPI, supplierPaymentsAPI } from '../services/api.js'

const METHODS = [['BANK', 'Bank transfer'], ['MPESA', 'M-Pesa'], ['CHEQUE', 'Cheque'], ['CASH', 'Cash']]

/**
 * Pays a supplier, optionally against one open bill.
 * Props: supplier {id, name}, bill? (locks to this bill), branch (uuid), onSaved(), onCancel()
 */
export default function SupplierPaymentForm({ supplier, bill, branch, onSaved, onCancel }) {
  const [bills, setBills] = useState(bill ? [bill] : [])
  const [billId, setBillId] = useState(bill?.id || '')
  const [amount, setAmount] = useState(bill ? String(bill.balance) : '')
  const [method, setMethod] = useState('BANK')
  const [reference, setReference] = useState('')
  const [date, setDate] = useState(todayISO())
  const [notes, setNotes] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (bill || !supplier) return
    setBills([]); setBillId('')
    supplierBillsAPI.list({ supplier: supplier.id, page_size: 100, ordering: 'due_date' })
      .then((d) => setBills(normalizeList(d).filter((b) => ['UNPAID', 'PARTIAL'].includes(b.status))))
      .catch(() => setBills([]))
  }, [supplier, bill])

  const selected = bills.find((b) => b.id === billId)
  const owed = useMemo(() => bills.reduce((s, b) => s + Number(b.balance), 0), [bills])

  const pick = (id) => {
    setBillId(id)
    const b = bills.find((x) => x.id === id)
    if (b) setAmount(String(b.balance))
  }

  const submit = async () => {
    setError('')
    const value = Number(amount)
    if (!supplier) return setError('Choose a supplier.')
    if (!(value > 0)) return setError('Enter an amount greater than zero.')
    if (selected && value > Number(selected.balance)) return setError(`That is more than the bill balance of ${formatKES(selected.balance)}.`)
    if (method !== 'CASH' && !reference.trim()) return setError('Enter the transaction or cheque reference.')
    const branchId = branch || selected?.branch
    if (!branchId) return setError('Select a branch first.')
    setBusy(true)
    try {
      await supplierPaymentsAPI.create({ supplier: supplier.id, bill: billId || null, branch: branchId, amount: value, method, reference: reference.trim(), payment_date: date, notes: notes.trim() })
      onSaved()
    } catch (e) { setError(errorMessage(e)) } finally { setBusy(false) }
  }

  return (
    <div style={{ display: 'grid', gap: 14 }}>
      {error && <Alert>{error}</Alert>}
      {!bill && supplier && (
        <Field label="Pay against bill" hint={bills.length ? `${bills.length} open bill(s), ${formatKES(owed)} payable.` : 'No open bills — this will be recorded as an advance.'}>
          <select className="select" value={billId} onChange={(e) => pick(e.target.value)}>
            <option value="">No specific bill</option>
            {bills.map((b) => <option key={b.id} value={b.id}>{b.bill_number} · due {fmtDate(b.due_date)} · {formatKES(b.balance)}</option>)}
          </select>
        </Field>
      )}
      <div className="form-grid">
        <Field label="Amount (KES)" required><input className="input" type="number" min="0" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
        <Field label="Payment date"><input className="input" type="date" max={todayISO()} value={date} onChange={(e) => setDate(e.target.value)} /></Field>
        <Field label="Method"><select className="select" value={method} onChange={(e) => setMethod(e.target.value)}>
          {METHODS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
        <Field label={method === 'CHEQUE' ? 'Cheque number' : 'Reference'} required={method !== 'CASH'}>
          <input className="input" value={reference} onChange={(e) => setReference(e.target.value)} />
        </Field>
        <Field label="Notes" span={2}><input className="input" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Optional" /></Field>
      </div>
      <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
        <button className="btn btn-secondary" onClick={onCancel}>Cancel</button>
        <button className="btn btn-primary" onClick={submit} disabled={busy}>{busy ? 'Paying…' : 'Record payment'}</button>
      </div>
    </div>
  )
}
