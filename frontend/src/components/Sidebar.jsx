import { useNavigate, useLocation } from 'react-router-dom';

const NAV_ITEMS = [
  { section: 'Overview', items: [
    { label: 'Dashboard', icon: '⬡', path: '/', id: 'nav-dashboard' },
    { label: 'Alerts', icon: '🔔', path: '/alerts', id: 'nav-alerts' },
  ]},
  { section: 'Evaluation', items: [
    { label: 'Evaluation Runs', icon: '▶', path: '/evaluations', id: 'nav-evaluations' },
    { label: 'Datasets', icon: '◈', path: '/datasets', id: 'nav-datasets' },
    { label: 'Pipelines', icon: '⊙', path: '/pipelines', id: 'nav-pipelines' },
  ]},
  { section: 'Operations', items: [
    { label: 'Canary Gate', icon: '⛳', path: '/canary', id: 'nav-canary' },
    { label: 'Prompt Repair', icon: '✦', path: '/repairs', id: 'nav-repairs' },
    { label: 'Traces', icon: '◎', path: '/traces', id: 'nav-traces' },
  ]},
];

export default function Sidebar() {
  const navigate = useNavigate();
  const location = useLocation();

  return (
    <aside className="sidebar">
      <div className="sidebar-logo">
        <div className="sidebar-logo-icon">🛡</div>
        <span className="sidebar-logo-text">RegressGuard</span>
        <span className="sidebar-logo-badge">v0.1</span>
      </div>

      <nav className="sidebar-nav">
        {NAV_ITEMS.map(section => (
          <div key={section.section}>
            <div className="sidebar-section-label">{section.section}</div>
            {section.items.map(item => (
              <button
                key={item.path}
                id={item.id}
                className={`sidebar-link ${location.pathname === item.path ? 'active' : ''}`}
                onClick={() => navigate(item.path)}
              >
                <span style={{ fontSize: 16 }}>{item.icon}</span>
                <span>{item.label}</span>
              </button>
            ))}
          </div>
        ))}
      </nav>

      <div style={{
        padding: 'var(--space-lg)',
        borderTop: '1px solid var(--border-subtle)',
        fontSize: 11,
        color: 'var(--text-muted)',
      }}>
        <div style={{ marginBottom: 4 }}>AI Regression Detection</div>
        <div style={{ color: 'var(--brand-primary)', fontWeight: 600 }}>PRISM + OPRO Engine</div>
      </div>
    </aside>
  );
}
