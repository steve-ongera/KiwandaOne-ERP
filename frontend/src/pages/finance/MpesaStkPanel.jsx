import { useEffect, useRef, useState } from 'react'
import { errorMessage, formatKES, mpesaAPI } from '../services/api.js'
import { Alert, Field } from './ui.jsx'

/**
 * M-Pesa STK Push: asks the customer's phone for their PIN, then polls until Safaricom's callback
 * has been processed. The payment (and invoice allocation) is recorded by the backend on success.
 *
 * Props: customer {id, business_name, phone}, invoice? {id, invoice_number, balance},
 *        defaultAmount, onSuccess(txn), onCancel()
 */
const POLL_MS = 3000
const MAX_POLLS = 30 // ~90 seconds

export default function MpesaStkPanel({ customer, invoice, defaultAmount, onSuccess, onCancel }) {
  const [phone, setPhone] = useState(customer?.phone || '')
  const [amount, setAmount] = useState(defaultAmount ?? invoice?.balance ?? '')
  const [stage, setStage] = useState('form') // form | waiting | success | failed
  const [txn, setTxn] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const timer = useRef(null)
  const polls = useRef(0)

  useEffect(() => () => clearTimeout(timer.current), [])

  const poll = (checkoutId) => {
    timer.current = setTimeout(async () => {
      polls.current += 1
      try {
        const t = await mpesaAPI.status(checkoutId)
        setTxn(t)
        if (t.status === 'SUCCESS') { setStage('success'); onSuccess?.(t); return }
        if (t.status === 'FAILED') { setStage('failed'); setError(t.result_desc || 'The payment was not completed.'); return }
      } catch { /* keep polling */ }
      if (polls.current >= MAX_POLLS) {
        setStage('failed')
        setError('No response from the customer’s phone yet. If they paid, the receipt will appear shortly — check Receipts before retrying.')
        return
      }
      poll(checkoutId)
    }, POLL_MS)
  }

  const send = async () => {
    setError('')
    if (!customer) return setError('Choose a customer first.')
    if (!phone.trim()) return setError('Enter the M-Pesa phone number.')
    if (!(Number(amount) >= 1)) return setError('Enter an amount of at least KES 1.')
    setBusy(true)
    try {
      const t = await mpesaAPI.stkPush({ customer: customer.id, invoice: invoice?.id || null, phone: phone.trim(), amount })
      setTxn(t)
      setStage('waiting')
      polls.current = 0
      poll(t.checkout_request_id)
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  if (stage === 'waiting') {
    return (
      <div className="stk-wait">
        <div className="spinner" />
        <strong>Waiting for the customer to enter their M-Pesa PIN…</strong>
        <p className="muted" style={{ margin: '6px 0 0' }}>
          A prompt for {formatKES(amount)} was sent to {txn?.phone}. This updates automatically.
        </p>
        <button className="btn btn-ghost btn-sm" style={{ marginTop: 12 }} onClick={() => { clearTimeout(timer.current); onCancel?.() }}>
          Stop waiting
        </button>
      </div>
    )
  }

  if (stage === 'success') {
    return (
      <div className="stk-wait">
        <i className="bi bi-check-circle-fill" style={{ fontSize: '2.4rem', color: 'var(--green)' }} />
        <h3 style={{ marginTop: 8 }}>Payment received</h3>
        <p className="muted" style={{ margin: '4px 0 0' }}>
          M-Pesa receipt <strong className="num">{txn?.mpesa_receipt}</strong> · {formatKES(txn?.amount)}
        </p>
        <button className="btn btn-primary" style={{ marginTop: 14 }} onClick={onCancel}>Done</button>
      </div>
    )
  }

  return (
    <div style={{ display: 'grid', gap: 14 }}>
      {stage === 'failed' && <Alert type="warning">{error}</Alert>}
      {stage === 'form' && error && <Alert>{error}</Alert>}
      <div className="form-grid">
        <Field label="M-Pesa phone number" hint="Safaricom number, e.g. 0712 345 678" required>
          <input className="input" inputMode="tel" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="07XX XXX XXX" />
        </Field>
        <Field label="Amount (KES)" hint={invoice ? `Invoice balance ${formatKES(invoice.balance)}` : undefined} required>
          <input className="input" type="number" min="1" step="1" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </Field>
      </div>
      <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
        {onCancel && <button className="btn btn-secondary" onClick={onCancel}>Cancel</button>}
        <button className="btn btn-primary" onClick={send} disabled={busy}>
          <i className="bi bi-phone" /> {busy ? 'Sending…' : stage === 'failed' ? 'Send again' : 'Send M-Pesa prompt'}
        </button>
      </div>
    </div>
  )
}
