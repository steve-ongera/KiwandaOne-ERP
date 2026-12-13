import { Link } from 'react-router-dom'

export default function NotFound() {
  return (
    <div className="card placeholder-page">
      <i className="bi bi-signpost" />
      <h2>Page not found</h2>
      <p>The link may be old. Use the menu, or go back to the dashboard.</p>
      <Link to="/dashboard" className="btn btn-secondary" style={{ marginTop: 16 }}>Go to dashboard</Link>
    </div>
  )
}
