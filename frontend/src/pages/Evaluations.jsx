import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import { format } from 'date-fns';

function StatusBadge({ status }) {
  const map = { completed: 'success', pending: 'info', running: 'warning', failed: 'danger', cancelled: 'neutral' };
  return <span className={`badge badge-${map[status] || 'neutral'}`}><span className={`status-dot ${map[status] || 'neutral'}`} />{status}</span>;
}

function TierBadge({ tier }) {
  const map = { deterministic: 'neutral', local_classifier: 'info', llm_judge: 'purple' };
  return <span className={`badge badge-${map[tier] || 'neutral'}`}>{tier?.replace('_', ' ')}</span>;
}

// ── Trigger Evaluation Modal ─────────────────────────
function TriggerModal({ onClose, onSuccess }) {
  const [form, setForm] = useState({ pipeline_version_id: '', dataset_id: '', triggered_by: 'manual' });
  const { data: pipelines } = useQuery({ queryKey: ['pipelines'], queryFn: api.getPipelines });
  const { data: datasets } = useQuery({ queryKey: ['datasets'], queryFn: api.getDatasets });
  const [selectedPipeline, setSelectedPipeline] = useState('');
  const { data: versions } = useQuery({
    queryKey: ['versions', selectedPipeline],
    queryFn: () => api.getPipelineVersions(selectedPipeline),
    enabled: !!selectedPipeline,
  });

  const mutation = useMutation({
    mutationFn: api.triggerEvaluation,
    onSuccess: () => { onSuccess(); onClose(); },
  });

  return (
    <div style={{
      position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.7)',
      display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000, backdropFilter: 'blur(4px)',
    }}>
      <div className="card" style={{ width: 480, maxWidth: '90vw' }}>
        <div className="card-header">
          <span className="card-title">▶ Trigger Evaluation Run</span>
          <button className="btn btn-secondary btn-sm" onClick={onClose}>✕</button>
        </div>
        <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-md)' }}>
          <div>
            <label style={{ fontSize: 12, color: 'var(--text-muted)', display: 'block', marginBottom: 6 }}>Pipeline</label>
            <select
              id="eval-select-pipeline"
              className="input"
              value={selectedPipeline}
              onChange={e => { setSelectedPipeline(e.target.value); setForm(f => ({ ...f, pipeline_version_id: '' })); }}
            >
              <option value="">Select a pipeline...</option>
              {pipelines?.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </div>

          {selectedPipeline && (
            <div>
              <label style={{ fontSize: 12, color: 'var(--text-muted)', display: 'block', marginBottom: 6 }}>Pipeline Version</label>
              <select
                id="eval-select-version"
                className="input"
                value={form.pipeline_version_id}
                onChange={e => setForm(f => ({ ...f, pipeline_version_id: e.target.value }))}
              >
                <option value="">Select a version...</option>
                {versions?.map(v => (
                  <option key={v.id} value={v.id}>
                    {v.version_hash.substring(0, 12)}... {v.is_baseline ? '(baseline)' : ''}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div>
            <label style={{ fontSize: 12, color: 'var(--text-muted)', display: 'block', marginBottom: 6 }}>Dataset</label>
            <select
              id="eval-select-dataset"
              className="input"
              value={form.dataset_id}
              onChange={e => setForm(f => ({ ...f, dataset_id: e.target.value }))}
            >
              <option value="">Select a dataset...</option>
              {datasets?.map(d => <option key={d.id} value={d.id}>{d.name} v{d.version} ({d.golden_count} cases)</option>)}
            </select>
          </div>

          {mutation.isError && (
            <div className="alert-banner danger">{mutation.error?.message}</div>
          )}

          <div className="flex gap-sm" style={{ justifyContent: 'flex-end', marginTop: 'var(--space-sm)' }}>
            <button className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button
              id="btn-confirm-trigger-eval"
              className="btn btn-primary"
              disabled={!form.pipeline_version_id || !form.dataset_id || mutation.isPending}
              onClick={() => mutation.mutate(form)}
            >
              {mutation.isPending ? <><span className="spinner" style={{ width: 14, height: 14 }} /> Running...</> : '▶ Start Evaluation'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

// ── Results Drawer ────────────────────────────────────
function ResultsDrawer({ runId, onClose }) {
  const { data: run } = useQuery({ queryKey: ['eval', runId], queryFn: () => api.getEvaluation(runId) });
  const { data: results } = useQuery({ queryKey: ['eval-results', runId], queryFn: () => api.getEvaluationResults(runId) });

  return (
    <div style={{
      position: 'fixed', top: 0, right: 0, bottom: 0, width: 560,
      background: 'var(--bg-surface)', borderLeft: '1px solid var(--border-medium)',
      zIndex: 200, overflowY: 'auto', display: 'flex', flexDirection: 'column',
    }}>
      <div style={{
        padding: 'var(--space-lg)', borderBottom: '1px solid var(--border-subtle)',
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
      }}>
        <div>
          <div style={{ fontWeight: 700, fontSize: 15 }}>Evaluation Results</div>
          <div className="font-mono text-sm" style={{ marginTop: 4, color: 'var(--text-muted)' }}>{runId?.substring(0, 12)}...</div>
        </div>
        <button className="btn btn-secondary btn-sm" onClick={onClose}>✕</button>
      </div>

      {run && (
        <div style={{ padding: 'var(--space-lg)', borderBottom: '1px solid var(--border-subtle)' }}>
          <div className="stat-grid" style={{ gridTemplateColumns: 'repeat(3, 1fr)', gap: 'var(--space-sm)' }}>
            {[
              { label: 'Accuracy', value: run.accuracy_score != null ? `${(run.accuracy_score * 100).toFixed(1)}%` : '—' },
              { label: 'Passed', value: run.passed_cases },
              { label: 'Failed', value: run.failed_cases },
            ].map(s => (
              <div key={s.label} style={{ background: 'var(--bg-glass)', padding: 'var(--space-md)', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)', textAlign: 'center' }}>
                <div style={{ fontSize: 20, fontWeight: 700 }}>{s.value}</div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 4 }}>{s.label}</div>
              </div>
            ))}
          </div>

          {run.accuracy_score != null && (
            <div style={{ marginTop: 'var(--space-md)' }}>
              <div className="progress-bar">
                <div className="progress-bar-fill" style={{ width: `${run.accuracy_score * 100}%` }} />
              </div>
            </div>
          )}
        </div>
      )}

      <div style={{ flex: 1, overflow: 'auto', padding: 'var(--space-md)' }}>
        {results?.map((result, i) => (
          <div
            key={result.id}
            style={{
              padding: 'var(--space-md)',
              marginBottom: 'var(--space-sm)',
              background: result.passed ? 'rgba(16,185,129,0.06)' : 'rgba(239,68,68,0.06)',
              border: `1px solid ${result.passed ? 'rgba(16,185,129,0.2)' : 'rgba(239,68,68,0.2)'}`,
              borderRadius: 'var(--radius-sm)',
            }}
          >
            <div className="flex items-center justify-between" style={{ marginBottom: 8 }}>
              <span style={{ fontSize: 12, fontWeight: 600, color: result.passed ? 'var(--brand-success)' : 'var(--brand-danger)' }}>
                {result.passed ? '✓ PASS' : '✗ FAIL'}
              </span>
              {result.tier_used && <TierBadge tier={result.tier_used} />}
              {result.score != null && (
                <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>Score: {result.score.toFixed(2)}</span>
              )}
            </div>

            {result.failure_reason && (
              <div style={{ fontSize: 12, color: 'var(--brand-danger)', marginBottom: 4 }}>
                ⚠ {result.failure_reason}
              </div>
            )}

            {result.actual_output && (
              <div className="code-block" style={{ marginTop: 8, maxHeight: 80, overflow: 'hidden', textOverflow: 'ellipsis' }}>
                {result.actual_output.substring(0, 200)}
                {result.actual_output.length > 200 ? '...' : ''}
              </div>
            )}

            {result.judge_reasoning && (
              <div style={{ fontSize: 11, color: 'var(--text-secondary)', marginTop: 8, fontStyle: 'italic' }}>
                Judge: {result.judge_reasoning}
              </div>
            )}
          </div>
        ))}

        {results?.length === 0 && (
          <div className="empty-state">
            <div className="empty-state-icon">▶</div>
            <div className="empty-state-title">No results yet</div>
            <div className="empty-state-desc">Results will appear when evaluation completes</div>
          </div>
        )}
      </div>
    </div>
  );
}

export default function Evaluations() {
  const [showTrigger, setShowTrigger] = useState(false);
  const [selectedRunId, setSelectedRunId] = useState(null);
  const qc = useQueryClient();

  const { data: evaluations, isLoading } = useQuery({
    queryKey: ['evaluations'],
    queryFn: () => api.getEvaluations({ limit: 50 }),
    refetchInterval: 10000,
  });

  return (
    <div>
      <div className="page-header flex justify-between items-center">
        <div>
          <h1 className="page-title">Evaluation Runs</h1>
          <p className="page-subtitle">Multi-tiered LLM quality assessment with statistical tracking</p>
        </div>
        <button id="btn-trigger-evaluation" className="btn btn-primary" onClick={() => setShowTrigger(true)}>
          ▶ New Evaluation
        </button>
      </div>

      {isLoading ? (
        <div style={{ display: 'flex', justifyContent: 'center', padding: 'var(--space-2xl)' }}>
          <div className="spinner" style={{ width: 32, height: 32 }} />
        </div>
      ) : (
        <div className="card">
          <div className="table-container">
            <table>
              <thead>
                <tr>
                  <th>Run ID</th>
                  <th>Status</th>
                  <th>Accuracy</th>
                  <th>Cases (Pass/Total)</th>
                  <th>Safety Score</th>
                  <th>Triggered By</th>
                  <th>Created</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {evaluations?.map(run => (
                  <tr key={run.id}>
                    <td className="font-mono" style={{ color: 'var(--text-muted)' }}>{run.id.substring(0, 12)}...</td>
                    <td><StatusBadge status={run.status} /></td>
                    <td>
                      {run.accuracy_score != null ? (
                        <div>
                          <span style={{ fontWeight: 700, color: run.accuracy_score >= 0.85 ? 'var(--brand-success)' : 'var(--brand-danger)' }}>
                            {(run.accuracy_score * 100).toFixed(1)}%
                          </span>
                          <div className="progress-bar" style={{ width: 60, marginTop: 4 }}>
                            <div className="progress-bar-fill" style={{ width: `${run.accuracy_score * 100}%` }} />
                          </div>
                        </div>
                      ) : '—'}
                    </td>
                    <td>{run.passed_cases}/{run.total_cases}</td>
                    <td>{run.safety_score != null ? `${(run.safety_score * 100).toFixed(1)}%` : '—'}</td>
                    <td><span className="badge badge-neutral">{run.triggered_by}</span></td>
                    <td className="text-muted text-sm">{run.created_at ? format(new Date(run.created_at), 'MMM d, HH:mm') : '—'}</td>
                    <td>
                      <button
                        id={`btn-view-results-${run.id.substring(0, 8)}`}
                        className="btn btn-secondary btn-sm"
                        onClick={() => setSelectedRunId(run.id)}
                      >
                        View Results
                      </button>
                    </td>
                  </tr>
                ))}
                {!evaluations?.length && (
                  <tr>
                    <td colSpan={8}>
                      <div className="empty-state">
                        <div className="empty-state-icon">▶</div>
                        <div className="empty-state-title">No evaluation runs</div>
                        <div className="empty-state-desc">Click "New Evaluation" to start your first run</div>
                      </div>
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {showTrigger && (
        <TriggerModal
          onClose={() => setShowTrigger(false)}
          onSuccess={() => qc.invalidateQueries(['evaluations'])}
        />
      )}
      {selectedRunId && (
        <ResultsDrawer runId={selectedRunId} onClose={() => setSelectedRunId(null)} />
      )}
    </div>
  );
}
