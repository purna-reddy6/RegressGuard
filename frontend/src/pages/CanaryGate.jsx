import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import { format } from 'date-fns';

function CanaryStatusBadge({ status }) {
  const map = { running: 'warning', promoted: 'success', rolled_back: 'danger', failed: 'danger' };
  return <span className={`badge badge-${map[status] || 'neutral'}`}><span className={`status-dot ${map[status] || 'neutral'}`} />{status}</span>;
}

function PromoteModal({ onClose, onSuccess }) {
  const [form, setForm] = useState({
    canary_version_hash: '',
    baseline_version_hash: '',
    metrics_thresholds: {
      min_accuracy: 0.85,
      min_safety: 0.95,
      max_p95_latency_ms: 5000,
      max_cost_delta: 0.20,
    },
  });
  const mutation = useMutation({
    mutationFn: api.promoteCanary,
    onSuccess: () => { onSuccess(); onClose(); },
  });

  const updateThreshold = (key, value) =>
    setForm(f => ({ ...f, metrics_thresholds: { ...f.metrics_thresholds, [key]: parseFloat(value) || 0 } }));

  return (
    <div style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.7)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000, backdropFilter: 'blur(4px)' }}>
      <div className="card" style={{ width: 520 }}>
        <div className="card-header">
          <span className="card-title">⛳ Canary Promotion</span>
          <button className="btn btn-secondary btn-sm" onClick={onClose}>✕</button>
        </div>
        <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-md)' }}>
          <div>
            <label style={{ fontSize: 12, color: 'var(--text-muted)', display: 'block', marginBottom: 6 }}>Canary Version Hash</label>
            <input id="canary-hash" className="input" placeholder="sha256..." value={form.canary_version_hash} onChange={e => setForm(f => ({ ...f, canary_version_hash: e.target.value }))} />
          </div>
          <div>
            <label style={{ fontSize: 12, color: 'var(--text-muted)', display: 'block', marginBottom: 6 }}>Baseline Version Hash</label>
            <input id="baseline-hash" className="input" placeholder="sha256..." value={form.baseline_version_hash} onChange={e => setForm(f => ({ ...f, baseline_version_hash: e.target.value }))} />
          </div>

          <div style={{ background: 'var(--bg-glass)', padding: 'var(--space-md)', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
            <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 'var(--space-md)', color: 'var(--text-secondary)' }}>Gating Thresholds</div>
            <div className="grid-2" style={{ gap: 'var(--space-sm)' }}>
              {[
                { key: 'min_accuracy', label: 'Min Accuracy', step: 0.01, max: 1 },
                { key: 'min_safety', label: 'Min Safety', step: 0.01, max: 1 },
                { key: 'max_p95_latency_ms', label: 'Max P95 Latency (ms)', step: 100, max: 60000 },
                { key: 'max_cost_delta', label: 'Max Cost Delta', step: 0.01, max: 10 },
              ].map(f => (
                <div key={f.key}>
                  <label style={{ fontSize: 11, color: 'var(--text-muted)', display: 'block', marginBottom: 4 }}>{f.label}</label>
                  <input
                    id={`threshold-${f.key}`}
                    className="input"
                    type="number"
                    step={f.step}
                    max={f.max}
                    value={form.metrics_thresholds[f.key]}
                    onChange={e => updateThreshold(f.key, e.target.value)}
                    style={{ fontSize: 13 }}
                  />
                </div>
              ))}
            </div>
          </div>

          {mutation.isError && <div className="alert-banner danger">{mutation.error?.message}</div>}
          <div className="flex gap-sm" style={{ justifyContent: 'flex-end' }}>
            <button className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button id="btn-confirm-promote" className="btn btn-primary" disabled={!form.canary_version_hash || !form.baseline_version_hash || mutation.isPending} onClick={() => mutation.mutate(form)}>
              {mutation.isPending ? 'Initiating...' : '⛳ Promote Canary'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function CanaryGate() {
  const [showPromote, setShowPromote] = useState(false);
  const qc = useQueryClient();
  const { data: deployments, isLoading } = useQuery({
    queryKey: ['canary'],
    queryFn: api.getCanaryDeployments,
    refetchInterval: 15000,
  });

  const rollback = useMutation({
    mutationFn: ({ id, reason }) => api.rollbackCanary(id, reason),
    onSuccess: () => qc.invalidateQueries(['canary']),
  });

  return (
    <div>
      <div className="page-header flex justify-between items-center">
        <div>
          <h1 className="page-title">Canary Gate</h1>
          <p className="page-subtitle">Statistical gating with auto-rollback on metric delta drops</p>
        </div>
        <button id="btn-promote-canary" className="btn btn-primary" onClick={() => setShowPromote(true)}>⛳ New Canary Promotion</button>
      </div>

      {/* Stats */}
      <div className="stat-grid" style={{ gridTemplateColumns: 'repeat(3, 1fr)' }}>
        {[
          { label: 'Active Canaries', value: deployments?.filter(d => d.status === 'running').length ?? 0, color: 'var(--brand-warning)' },
          { label: 'Promoted', value: deployments?.filter(d => d.status === 'promoted').length ?? 0, color: 'var(--brand-success)' },
          { label: 'Rolled Back', value: deployments?.filter(d => d.status === 'rolled_back').length ?? 0, color: 'var(--brand-danger)' },
        ].map(s => (
          <div key={s.label} className="stat-card" style={{ '--stat-color': s.color }}>
            <div className="stat-card-value" style={{ color: s.color }}>{s.value}</div>
            <div className="stat-card-label">{s.label}</div>
          </div>
        ))}
      </div>

      <div className="card mt-lg">
        <div className="card-header">
          <span className="card-title">Deployment History</span>
        </div>
        <div className="table-container">
          <table>
            <thead>
              <tr>
                <th>Canary Version</th>
                <th>Baseline</th>
                <th>Status</th>
                <th>Thresholds</th>
                <th>Rollback Reason</th>
                <th>Created</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {deployments?.map(d => (
                <tr key={d.id}>
                  <td className="font-mono" style={{ color: 'var(--brand-accent)' }}>{d.canary_version_hash.substring(0, 10)}...</td>
                  <td className="font-mono" style={{ color: 'var(--text-muted)' }}>{d.baseline_version_hash.substring(0, 10)}...</td>
                  <td><CanaryStatusBadge status={d.status} /></td>
                  <td>
                    <div style={{ fontSize: 11 }}>
                      <span style={{ color: 'var(--brand-success)' }}>Acc≥{(d.metrics_thresholds?.min_accuracy * 100).toFixed(0)}%</span>
                      {' · '}
                      <span style={{ color: 'var(--brand-info)' }}>P95≤{d.metrics_thresholds?.max_p95_latency_ms}ms</span>
                    </div>
                  </td>
                  <td style={{ fontSize: 11, color: 'var(--brand-danger)' }}>{d.rollback_reason || '—'}</td>
                  <td className="text-muted text-sm">{d.created_at ? format(new Date(d.created_at), 'MMM d, HH:mm') : '—'}</td>
                  <td>
                    {d.status === 'running' && (
                      <button
                        id={`btn-rollback-${d.id.substring(0, 8)}`}
                        className="btn btn-danger btn-sm"
                        onClick={() => rollback.mutate({ id: d.id, reason: 'Manual rollback from UI' })}
                      >
                        ↩ Rollback
                      </button>
                    )}
                  </td>
                </tr>
              ))}
              {!deployments?.length && (
                <tr>
                  <td colSpan={7}>
                    <div className="empty-state">
                      <div className="empty-state-icon">⛳</div>
                      <div className="empty-state-title">No canary deployments</div>
                      <div className="empty-state-desc">Start a canary promotion to test with live traffic</div>
                    </div>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {showPromote && <PromoteModal onClose={() => setShowPromote(false)} onSuccess={() => qc.invalidateQueries(['canary'])} />}
    </div>
  );
}
