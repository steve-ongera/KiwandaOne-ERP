import { useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../../App.jsx'
import { errorMessage } from '../../services/api.js'

export default function Login() {
  const { user, login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [form, setForm] = useState({ username: '', password: '' })
  const [show, setShow] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  if (user) return <Navigate to={location.state?.from || '/dashboard'} replace />

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      await login(form.username.trim(), form.password)
      navigate(location.state?.from || '/dashboard', { replace: true })
    } catch (err) {
      setError(err?.response?.status === 401 ? 'Wrong username or password.' : errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login-page">
      <aside className="login-aside">
        <div className="sidebar-brand" style={{ padding: 0, border: 0, height: 'auto' }}>
          <div className="brand-mark"><i className="bi bi-buildings-fill" /></div>
          <div className="brand-name">Kiwanda<span>One</span></div>
        </div>
        <div>
          <h2>From the production line to the retailer’s shelf.</h2>
          <p>Plan production, track every batch to expiry, load trucks, take orders on the route and collect by M-Pesa — across all your plants and depots.</p>
          <div className="flow-line">
            <span><i className="bi bi-gear-wide-connected" /> Make</span>
            <span><i className="bi bi-boxes" /> Store</span>
            <span><i className="bi bi-truck" /> Move</span>
            <span><i className="bi bi-shop" /> Sell</span>
            <span><i className="bi bi-cash-coin" /> Collect</span>
          </div>
        </div>
        <small style={{ color: 'var(--on-ink-muted)' }}>© {new Date().getFullYear()} KiwandaOne ERP</small>
      </aside>

      <div className="login-form-wrap">
        <form className="login-form" onSubmit={submit} noValidate>
          <div>
            <h1>Sign in</h1>
            <p className="muted" style={{ margin: '4px 0 0' }}>Use the account your administrator created for you.</p>
          </div>
          {error && <div className="alert alert-danger"><i className="bi bi-exclamation-circle" />{error}</div>}
          <div className="field">
            <label htmlFor="username">Username</label>
            <input id="username" className="input" autoComplete="username" autoFocus value={form.username}
              onChange={(e) => setForm({ ...form, username: e.target.value })} required />
          </div>
          <div className="field">
            <label htmlFor="password">Password</label>
            <div style={{ position: 'relative' }}>
              <input id="password" className="input" type={show ? 'text' : 'password'} autoComplete="current-password"
                value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required
                style={{ paddingRight: 42 }} />
              <button type="button" className="icon-btn" onClick={() => setShow(!show)}
                aria-label={show ? 'Hide password' : 'Show password'} style={{ position: 'absolute', right: 0, top: 0 }}>
                <i className={`bi ${show ? 'bi-eye-slash' : 'bi-eye'}`} />
              </button>
            </div>
          </div>
          <button className="btn btn-primary btn-block" disabled={busy || !form.username || !form.password}>
            {busy ? <><span className="spinner" style={{ width: 16, height: 16, borderTopColor: '#fff' }} /> Signing in…</> : 'Sign in'}
          </button>
        </form>
      </div>
    </div>
  )
}
