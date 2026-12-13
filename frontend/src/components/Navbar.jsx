import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../App.jsx'
import { branchesAPI, notificationsAPI, normalizeList } from '../services/api.js'
import { ALL_NAV_ITEMS, ROLES, initials } from './Sidebar.jsx'

const NOTIF_ICONS = {
  STOCK: 'bi-box-seam', PRODUCTION: 'bi-gear-wide-connected', SALES: 'bi-receipt',
  FINANCE: 'bi-cash-coin', FLEET: 'bi-truck', INFO: 'bi-info-circle',
}

const timeAgo = (iso) => {
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins} min ago`
  const hrs = Math.round(mins / 60)
  if (hrs < 24) return `${hrs} h ago`
  return new Date(iso).toLocaleDateString('en-KE', { day: 'numeric', month: 'short' })
}

function useOutsideClose(ref, open, close) {
  useEffect(() => {
    if (!open) return
    const onDown = (e) => ref.current && !ref.current.contains(e.target) && close()
    const onKey = (e) => e.key === 'Escape' && close()
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey) }
  }, [ref, open, close])
}

export default function Navbar({ onToggleSidebar }) {
  const { user, logout, branch, setBranch } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()

  const [branches, setBranches] = useState([])
  const [unread, setUnread] = useState(0)
  const [notifs, setNotifs] = useState([])
  const [notifOpen, setNotifOpen] = useState(false)
  const [userOpen, setUserOpen] = useState(false)
  const notifRef = useRef(null)
  const userRef = useRef(null)
  useOutsideClose(notifRef, notifOpen, () => setNotifOpen(false))
  useOutsideClose(userRef, userOpen, () => setUserOpen(false))

  const canSwitchBranch = user?.role === ROLES.ADMIN || user?.role === ROLES.GM || user?.is_superuser
  const current = ALL_NAV_ITEMS.find((i) => location.pathname.startsWith(i.path))

  useEffect(() => {
    if (canSwitchBranch) branchesAPI.all({ is_active: true, branch: '' }).then(setBranches).catch(() => setBranches([]))
  }, [canSwitchBranch])

  useEffect(() => {
    const load = () => notificationsAPI.unreadCount().then((d) => setUnread(d.count)).catch(() => {})
    load()
    const id = setInterval(load, 60000)
    return () => clearInterval(id)
  }, [])

  const openNotifications = async () => {
    const next = !notifOpen
    setNotifOpen(next)
    setUserOpen(false)
    if (next) {
      try { setNotifs(normalizeList(await notificationsAPI.list({ page_size: 15 }))) } catch { setNotifs([]) }
    }
  }

  const openNotification = async (n) => {
    if (!n.is_read) {
      await notificationsAPI.markRead(n.id).catch(() => {})
      setUnread((u) => Math.max(0, u - 1))
    }
    setNotifOpen(false)
    if (n.link) navigate(n.link)
  }

  const markAllRead = async () => {
    await notificationsAPI.markAllRead().catch(() => {})
    setUnread(0)
    setNotifs((list) => list.map((n) => ({ ...n, is_read: true })))
  }

  return (
    <header className="navbar">
      <button className="icon-btn" onClick={onToggleSidebar} aria-label="Toggle navigation">
        <i className="bi bi-list" />
      </button>

      <div className="navbar-title">
        {current && <div className="crumb">{current.group}</div>}
        <h1>{current?.label || 'KiwandaOne'}</h1>
      </div>

      <div className="navbar-actions">
        {canSwitchBranch ? (
          <label className="branch-select" title="Branch shown on every page">
            <i className="bi bi-geo-alt-fill" />
            <span className="sr-only">Branch</span>
            <select value={branch} onChange={(e) => setBranch(e.target.value)}>
              <option value="">All branches</option>
              {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </select>
          </label>
        ) : user?.branch_name ? (
          <span className="branch-chip"><i className="bi bi-geo-alt" /> {user.branch_name}</span>
        ) : null}

        <div className="dropdown" ref={notifRef}>
          <button className="icon-btn" onClick={openNotifications} aria-label={`Notifications, ${unread} unread`}>
            <i className="bi bi-bell" />
            {unread > 0 && <span className="dot">{unread > 99 ? '99+' : unread}</span>}
          </button>
          {notifOpen && (
            <div className="dropdown-menu notif-menu">
              <div className="dropdown-header">
                Notifications
                {unread > 0 && <button className="btn btn-ghost btn-sm" onClick={markAllRead}>Mark all read</button>}
              </div>
              {notifs.length === 0 ? (
                <div className="notif-empty">No notifications yet. Low stock, approvals and QC alerts will show here.</div>
              ) : notifs.map((n) => (
                <div key={n.id} className={`notif-item${n.is_read ? '' : ' unread'}`} onClick={() => openNotification(n)}>
                  <i className={`bi ${NOTIF_ICONS[n.category] || NOTIF_ICONS.INFO}`} />
                  <div>
                    <strong>{n.title}</strong>
                    <p>{n.message}</p>
                    <p className="muted">{timeAgo(n.created_at)}</p>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="dropdown" ref={userRef}>
          <button className="user-btn" onClick={() => { setUserOpen(!userOpen); setNotifOpen(false) }} aria-haspopup="menu">
            <div className="avatar">{initials(user?.full_name)}</div>
            <div className="meta">
              <strong>{user?.full_name}</strong>
              <span>{user?.role_display}</span>
            </div>
            <i className="bi bi-chevron-down muted" />
          </button>
          {userOpen && (
            <div className="dropdown-menu" role="menu">
              <div className="dropdown-header" style={{ flexDirection: 'column', alignItems: 'flex-start', gap: 2 }}>
                {user?.full_name}
                <span className="muted" style={{ fontWeight: 500, fontSize: 'var(--fs-xs)' }}>{user?.email || user?.username}</span>
              </div>
              <div className="dropdown-divider" />
              <button className="dropdown-item" onClick={() => { setUserOpen(false); navigate('/profile') }}>
                <i className="bi bi-person-circle" /> My profile
              </button>
              <button className="dropdown-item" onClick={() => { setUserOpen(false); navigate('/dashboard') }}>
                <i className="bi bi-speedometer2" /> Dashboard
              </button>
              <div className="dropdown-divider" />
              <button className="dropdown-item danger" onClick={logout}>
                <i className="bi bi-box-arrow-right" /> Sign out
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
  )
}
