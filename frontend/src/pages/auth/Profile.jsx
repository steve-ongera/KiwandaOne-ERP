import { useState } from 'react'
import { useAuth } from '../App.jsx'
import { authAPI, errorMessage } from '../services/api.js'

export default function Profile() {
  const { user } = useAuth()
  const [pw, setPw] = useState({ old_password: '', new_password: '', confirm: '' })
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)

  const changePassword = async (e) => {
    e.preventDefault()
    if (pw.new_password !== pw.confirm) return setMsg({ type: 'danger', text: 'New passwords do not match.' })
    setBusy(true)
    try {
      await authAPI.changePassword(pw.old_password, pw.new_password)
      setPw({ old_password: '', new_password: '', confirm: '' })
      setMsg({ type: 'success', text: 'Password changed.' })
    } catch (err) {
      setMsg({ type: 'danger', text: errorMessage(err) })
    } finally {
      setBusy(false)
    }
  }

  const details = [['Name', user.full_name], ['Username', user.username], ['Email', user.email || '—'], ['Phone', user.phone || '—'],
    ['Role', user.role_display], ['Branch', user.branch_name || 'All branches'], ['Employee no.', user.employee_no || '—']]

  return (
    <div style={{ display: 'grid', gap: 16, maxWidth: 900 }}>
      <div className="card">
        <div className="card-header"><h3>My details</h3></div>
        <div className="card-body form-grid">
          {details.map(([label, value]) => (
            <div className="field" key={label}><label>{label}</label><div>{value}</div></div>
          ))}
        </div>
      </div>

      <form className="card" onSubmit={changePassword}>
        <div className="card-header"><h3>Change password</h3></div>
        <div className="card-body" style={{ display: 'grid', gap: 14 }}>
          {msg && <div className={`alert alert-${msg.type}`}>{msg.text}</div>}
          <div className="form-grid">
            <div className="field"><label htmlFor="old">Current password</label>
              <input id="old" type="password" className="input" value={pw.old_password} onChange={(e) => setPw({ ...pw, old_password: e.target.value })} /></div>
            <div className="field"><label htmlFor="new">New password</label>
              <input id="new" type="password" className="input" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} />
              <span className="hint">At least 8 characters.</span></div>
            <div className="field"><label htmlFor="confirm">Repeat new password</label>
              <input id="confirm" type="password" className="input" value={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value })} /></div>
          </div>
          <div><button className="btn btn-primary" disabled={busy || !pw.old_password || !pw.new_password}>Change password</button></div>
        </div>
      </form>
    </div>
  )
}
