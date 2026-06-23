import { useQuery } from '@tanstack/react-query';
import {
  AreaChart, Area, LineChart, Line, BarChart, Bar,
  XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid,
} from 'recharts';
import { api } from '../api/client';
import { format } from 'date-fns';

// ─── Custom Tooltip ───────────────────────────────────
function CustomTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="custom-tooltip">
      <div className="custom-tooltip-label">{label}</div>
      {payload.map((p, i) => (
        <div key={i} style={{ color: p.color }}>
          <span style={{ fontSize: 11, opacity: 0.7 }}>{p.name}: </span>
          <span className="custom-tooltip-value">{typeof p.value === 'number' ? p.value.toFixed(3) : p.value}</span>
        </div>
      ))}
    </div>
  );
}

// ─── Stat Card ────────────────────────────────────────
function StatCard({ icon, label, value, delta, color, bg, glow }) {
  return (
    <div
      className="stat-card"
      style={{ '--stat-color': color, '--stat-bg': bg, '--stat-glow': glow }}
    >
      <div className="stat-card-icon">{icon}</div>
      <div className="stat-card-value">{value ?? '—'}</div>
      <div className="stat-card-label">{label}</div>
      {delta !== undefined && (
        <div className={`stat-card-delta ${delta > 0 ? 'positive' : delta < 0 ? 'negative' : 'neutral'}`}>
          {delta > 0 ? '▲' : delta < 0 ? '▼' : '●'} {Math.abs(delta).toFixed(1)}%
        </div>
      )}
    </div>
  );
}

// ─── Status Badge ─────────────────────────────────────
function StatusBadge({ status }) {
  const map = {
    completed: 'success', pending: 'info', running: 'warning',
    failed: 'danger', cancelled: 'neutral',
  };
  return (
    <span className={`badge badge-${map[status] || 'neutral'}`}>
      <span className={`status-dot ${map[status] || 'neutral'}`} />
      {status}
    </span>
  );
}

// ─── Mock chart data ──────────────────────────────────
const generateMockTimeseries = (n = 24, base = 0.85, variance = 0.05) =>
  Array.from({ length: n }, (_, i) => ({
    time: `${String(i).padStart(2, '0')}:00`,
    accuracy: Math.min(1, Math.max(0, base + (Math.random() - 0.5) * variance)),
    safety: Math.min(1, Math.max(0, 0.95 + (Math.random() - 0.5) * 0.02)),
    latency: Math.round(200 + Math.random() * 300),
    cost: +(Math.random() * 0.05).toFixed(4),
  }));

const MOCK_DATA = generateMockTimeseries();

export default function Dashboard() {
  const { data: summary } = useQuery({
    queryKey: ['summary'],
    queryFn: api.summary,
    refetchInterval: 30000,
  });

  const { data: alerts } = useQuery({
    queryKey: ['alerts'],
    queryFn: api.getAlerts,
    refetchInterval: 30000,
  });

  const { data: evaluations } = useQuery({
    queryKey: ['evaluations'],
    queryFn: () => api.getEvaluations({ limit: 10 }),
    refetchInterval: 15000,
  });

  return (
    <div>
      <div className="page-header flex justify-between items-center">
        <div>
          <h1 className="page-title">System Dashboard</h1>
          <p className="page-subtitle">Real-time AI regression monitoring · {new Date().toLocaleString()}</p>
        </div>
        <button id="btn-refresh-dashboard" className="btn btn-secondary btn-sm" onClick={() => window.location.reload()}>
          ↻ Refresh
        </button>
      </div>

      {/* ── Stats Row ── */}
      <div className="stat-grid">
        <StatCard
          icon="⊙"
          label="Pipelines"
          value={summary?.pipelines ?? '—'}
          color="var(--brand-primary)"
          bg="rgba(99,102,241,0.15)"
          glow="rgba(99,102,241,0.3)"
        />
        <StatCard
          icon="▶"
          label="Eval Runs"
          value={summary?.evaluation_runs?.total ?? '—'}
          color="var(--brand-accent)"
          bg="rgba(34,211,238,0.12)"
          glow="rgba(34,211,238,0.2)"
        />
        <StatCard
          icon="◈"
          label="Datasets"
          value={summary?.datasets ?? '—'}
          color="var(--brand-secondary)"
          bg="rgba(139,92,246,0.12)"
          glow="rgba(139,92,246,0.2)"
        />
        <StatCard
          icon="⛳"
          label="Active Canaries"
          value={summary?.active_canaries ?? '—'}
          color="var(--brand-warning)"
          bg="rgba(245,158,11,0.12)"
          glow="rgba(245,158,11,0.2)"
        />
        <StatCard
          icon="🔔"
          label="Open Alerts"
          value={summary?.unresolved_alerts ?? '—'}
          color={(summary?.unresolved_alerts ?? 0) > 0 ? 'var(--brand-danger)' : 'var(--brand-success)'}
          bg={(summary?.unresolved_alerts ?? 0) > 0 ? 'rgba(239,68,68,0.12)' : 'rgba(16,185,129,0.12)'}
          glow={(summary?.unresolved_alerts ?? 0) > 0 ? 'rgba(239,68,68,0.2)' : 'rgba(16,185,129,0.2)'}
        />
      </div>

      {/* ── Charts ── */}
      <div className="grid-2 mt-lg">
        {/* Accuracy over time */}
        <div className="card">
          <div className="card-header">
            <span className="card-title">Accuracy Score (24h)</span>
            <span className="badge badge-success">Live</span>
          </div>
          <div className="card-body">
            <ResponsiveContainer width="100%" height={200}>
              <AreaChart data={MOCK_DATA} margin={{ top: 5, right: 5, left: -20, bottom: 5 }}>
                <defs>
                  <linearGradient id="gradAcc" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#6366f1" stopOpacity={0.3} />
                    <stop offset="95%" stopColor="#6366f1" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="time" tick={{ fontSize: 10 }} interval={5} />
                <YAxis domain={[0.7, 1.0]} tickFormatter={v => `${(v*100).toFixed(0)}%`} />
                <Tooltip content={<CustomTooltip />} />
                <Area type="monotone" dataKey="accuracy" stroke="#6366f1" fill="url(#gradAcc)" strokeWidth={2} name="Accuracy" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Safety Rate */}
        <div className="card">
          <div className="card-header">
            <span className="card-title">Safety Pass Rate (24h)</span>
            <span className="badge badge-success">Live</span>
          </div>
          <div className="card-body">
            <ResponsiveContainer width="100%" height={200}>
              <AreaChart data={MOCK_DATA} margin={{ top: 5, right: 5, left: -20, bottom: 5 }}>
                <defs>
                  <linearGradient id="gradSafety" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#10b981" stopOpacity={0.3} />
                    <stop offset="95%" stopColor="#10b981" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="time" tick={{ fontSize: 10 }} interval={5} />
                <YAxis domain={[0.9, 1.0]} tickFormatter={v => `${(v*100).toFixed(0)}%`} />
                <Tooltip content={<CustomTooltip />} />
                <Area type="monotone" dataKey="safety" stroke="#10b981" fill="url(#gradSafety)" strokeWidth={2} name="Safety" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Latency Distribution */}
        <div className="card">
          <div className="card-header">
            <span className="card-title">P95 Latency (ms)</span>
          </div>
          <div className="card-body">
            <ResponsiveContainer width="100%" height={200}>
              <BarChart data={MOCK_DATA.filter((_, i) => i % 3 === 0)} margin={{ top: 5, right: 5, left: -20, bottom: 5 }}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="time" tick={{ fontSize: 10 }} />
                <YAxis tickFormatter={v => `${v}ms`} />
                <Tooltip content={<CustomTooltip />} />
                <Bar dataKey="latency" fill="#8b5cf6" radius={[4, 4, 0, 0]} name="Latency" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Token Cost */}
        <div className="card">
          <div className="card-header">
            <span className="card-title">Token Cost ($)</span>
          </div>
          <div className="card-body">
            <ResponsiveContainer width="100%" height={200}>
              <LineChart data={MOCK_DATA} margin={{ top: 5, right: 5, left: -20, bottom: 5 }}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="time" tick={{ fontSize: 10 }} interval={5} />
                <YAxis tickFormatter={v => `$${v.toFixed(3)}`} />
                <Tooltip content={<CustomTooltip />} />
                <Line type="monotone" dataKey="cost" stroke="#f59e0b" strokeWidth={2} dot={false} name="Cost" />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* ── Recent Evaluations ── */}
      <div className="card mt-lg">
        <div className="card-header">
          <span className="card-title">Recent Evaluation Runs</span>
          <button id="btn-view-all-evals" className="btn btn-secondary btn-sm" onClick={() => window.location.href = '/evaluations'}>
            View All →
          </button>
        </div>
        <div className="table-container">
          <table>
            <thead>
              <tr>
                <th>Run ID</th>
                <th>Status</th>
                <th>Accuracy</th>
                <th>Cases</th>
                <th>Triggered By</th>
                <th>Created</th>
              </tr>
            </thead>
            <tbody>
              {evaluations?.length > 0 ? (
                evaluations.map(run => (
                  <tr key={run.id}>
                    <td className="font-mono" style={{ color: 'var(--text-muted)' }}>{run.id.substring(0, 8)}...</td>
                    <td><StatusBadge status={run.status} /></td>
                    <td>
                      {run.accuracy_score != null ? (
                        <span style={{ color: run.accuracy_score >= 0.85 ? 'var(--brand-success)' : 'var(--brand-danger)', fontWeight: 600 }}>
                          {(run.accuracy_score * 100).toFixed(1)}%
                        </span>
                      ) : '—'}
                    </td>
                    <td>{run.passed_cases}/{run.total_cases}</td>
                    <td><span className="badge badge-neutral">{run.triggered_by}</span></td>
                    <td className="text-muted text-sm">{run.created_at ? format(new Date(run.created_at), 'MMM d, HH:mm') : '—'}</td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={6}>
                    <div className="empty-state" style={{ padding: 'var(--space-xl)' }}>
                      <div className="empty-state-icon">▶</div>
                      <div className="empty-state-title">No evaluation runs yet</div>
                      <div className="empty-state-desc">Trigger your first evaluation from the Evaluations page</div>
                    </div>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* ── Active Alerts ── */}
      {alerts?.length > 0 && (
        <div className="card mt-lg">
          <div className="card-header">
            <span className="card-title">Active Alerts</span>
            <span className="badge badge-danger">{alerts.length} unresolved</span>
          </div>
          <div className="card-body">
            {alerts.slice(0, 5).map(alert => (
              <div
                key={alert.id}
                className={`alert-banner ${alert.severity === 'critical' ? 'danger' : alert.severity === 'warning' ? 'warning' : 'success'}`}
              >
                <span style={{ fontSize: 18 }}>{alert.severity === 'critical' ? '🚨' : '⚠️'}</span>
                <div>
                  <div style={{ fontWeight: 600, fontSize: 13 }}>{alert.title}</div>
                  <div style={{ fontSize: 12, opacity: 0.8 }}>{alert.message}</div>
                </div>
                {alert.metric_value != null && (
                  <div style={{ marginLeft: 'auto', textAlign: 'right', fontSize: 12 }}>
                    <div>Current: {alert.metric_value.toFixed(3)}</div>
                    <div>Threshold: {alert.threshold_value?.toFixed(3)}</div>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
