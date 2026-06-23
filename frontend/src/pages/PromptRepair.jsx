import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import { format } from 'date-fns';

function RepairStatusBadge({ status }) {
  const map = { analyzing: 'info', generating: 'warning', simulating: 'warning', completed: 'success', failed: 'danger' };
  return <span className={`badge badge-${map[status] || 'neutral'}`}><span className={`status-dot ${map[status] || 'neutral'}`} />{status}</span>;
}

function TriggerRepairModal({ onClose, onSuccess }) {
  const [form, setForm] = useState({ pipeline_version_id: '', failing_run_id: '', max_iterations: 5 });
  const { data: pipelines } = useQuery({ queryKey: ['pipelines'], queryFn: api.getPipelines });
  const { data: evaluations } = useQuery({ queryKey: ['evaluations'], queryFn: () => api.getEvaluations({ limit: 50 }) });
  const failedEvals = evaluations?.filter(e => e.status === 'completed' && (e.accuracy_score || 0) < 0.95) || [];

  const mutation = useMutation({
    mutationFn: api.triggerRepair,
    onSuccess: () => { onSuccess(); onClose(); },
  });

  return (
    <div style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.7)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000, backdropFilter: 'blur(4px)' }}>
      <div className="card" style={{ width: 500 }}>
        <div className="card-header">
          <span className="card-title">✦ Trigger Prompt Repair</span>
          <button className="btn btn-secondary btn-sm" onClick={onClose}>✕</button>
        </div>
        <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-md)' }}>
          <div className="alert-banner warning" style={{ fontSize: 12 }}>
            <span>⚠️</span>
            <div>PRISM + OPRO will generate up to {form.max_iterations}×8 candidate prompts and simulate each. This may take several minutes and use LLM API credits.</div>
          </div>

          <div>
            <label style={{ fontSize: 12, color: 'var(--text-muted)', display: 'block', marginBottom: 6 }}>Pipeline Version ID</label>
            <input id="repair-pipeline-version-id" className="input" placeholder="UUID of the pipeline version to repair" value={form.pipeline_version_id} onChange={e => setForm(f => ({ ...f, pipeline_version_id: e.target.value }))} />
          </div>

          <div>
            <label style={{ fontSize: 12, color: 'var(--text-muted)', display: 'block', marginBottom: 6 }}>Failing Evaluation Run</label>
            <select id="repair-failing-run" className="input" value={form.failing_run_id} onChange={e => setForm(f => ({ ...f, failing_run_id: e.target.value }))}>
              <option value="">Select a failing run...</option>
              {failedEvals.map(e => (
                <option key={e.id} value={e.id}>
                  {e.id.substring(0, 12)}... — Accuracy: {e.accuracy_score != null ? `${(e.accuracy_score * 100).toFixed(1)}%` : 'N/A'}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label style={{ fontSize: 12, color: 'var(--text-muted)', display: 'block', marginBottom: 6 }}>Max Iterations: {form.max_iterations}</label>
            <input id="repair-max-iterations" type="range" min={1} max={10} value={form.max_iterations} onChange={e => setForm(f => ({ ...f, max_iterations: parseInt(e.target.value) }))} style={{ width: '100%' }} />
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, color: 'var(--text-muted)' }}>
              <span>1 (fast)</span><span>10 (thorough)</span>
            </div>
          </div>

          {mutation.isError && <div className="alert-banner danger">{mutation.error?.message}</div>}
          <div className="flex gap-sm" style={{ justifyContent: 'flex-end' }}>
            <button className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button id="btn-confirm-repair" className="btn btn-primary" disabled={!form.pipeline_version_id || !form.failing_run_id || mutation.isPending} onClick={() => mutation.mutate(form)}>
              {mutation.isPending ? 'Initiating...' : '✦ Start Repair'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

function JobDetail({ jobId, onClose }) {
  const { data: job } = useQuery({ queryKey: ['repair-job', jobId], queryFn: () => api.getRepairJob(jobId), refetchInterval: 5000 });

  return (
    <div style={{ position: 'fixed', top: 0, right: 0, bottom: 0, width: 560, background: 'var(--bg-surface)', borderLeft: '1px solid var(--border-medium)', zIndex: 200, overflowY: 'auto', display: 'flex', flexDirection: 'column' }}>
      <div style={{ padding: 'var(--space-lg)', borderBottom: '1px solid var(--border-subtle)', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div>
          <div style={{ fontWeight: 700, fontSize: 15 }}>Repair Job Details</div>
          <div className="font-mono text-sm" style={{ marginTop: 2, color: 'var(--text-muted)' }}>{jobId?.substring(0, 16)}...</div>
        </div>
        <button className="btn btn-secondary btn-sm" onClick={onClose}>✕</button>
      </div>

      {job && (
        <div style={{ padding: 'var(--space-lg)' }}>
          <div className="flex items-center gap-md" style={{ marginBottom: 'var(--space-lg)' }}>
            <RepairStatusBadge status={job.status} />
            <span style={{ fontSize: 13, color: 'var(--text-muted)' }}>Iteration {job.iterations}</span>
          </div>

          {job.error_summary && (
            <div>
              <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-muted)', marginBottom: 'var(--space-sm)' }}>ERROR SUMMARY</div>
              <div className="code-block">{job.error_summary}</div>
            </div>
          )}

          {job.winning_prompt && (
            <div style={{ marginTop: 'var(--space-lg)' }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--brand-success)', marginBottom: 'var(--space-sm)' }}>✓ WINNING PROMPT</div>
              <div className="code-block" style={{ color: 'var(--text-primary)' }}>{job.winning_prompt}</div>
              {job.git_commit_hash && (
                <div style={{ marginTop: 8, fontSize: 11, color: 'var(--text-muted)' }}>
                  Git commit: <span className="font-mono">{job.git_commit_hash.substring(0, 12)}</span>
                </div>
              )}
            </div>
          )}

          {job.candidate_prompts?.length > 0 && (
            <div style={{ marginTop: 'var(--space-lg)' }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-muted)', marginBottom: 'var(--space-sm)' }}>CANDIDATE HISTORY ({job.candidate_prompts.length})</div>
              {job.candidate_prompts.map((c, i) => (
                <div key={i} style={{ padding: 'var(--space-sm)', marginBottom: 'var(--space-sm)', background: 'var(--bg-glass)', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
                  <div className="flex justify-between" style={{ marginBottom: 4 }}>
                    <span style={{ fontSize: 11, fontWeight: 600 }}>Iteration {c.iteration} · Variant {c.variant_id}</span>
                    <span style={{ fontSize: 12, fontWeight: 700, color: c.accuracy >= 0.95 ? 'var(--brand-success)' : c.accuracy >= 0.7 ? 'var(--brand-warning)' : 'var(--brand-danger)' }}>
                      {(c.accuracy * 100).toFixed(1)}%
                    </span>
                  </div>
                  {c.strategy && <div style={{ fontSize: 11, color: 'var(--text-muted)', fontStyle: 'italic' }}>{c.strategy}</div>}
                  <div className="progress-bar" style={{ marginTop: 6 }}>
                    <div className="progress-bar-fill" style={{ width: `${c.accuracy * 100}%` }} />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default function PromptRepair() {
  const [showTrigger, setShowTrigger] = useState(false);
  const [selectedJobId, setSelectedJobId] = useState(null);
  const qc = useQueryClient();
  const { data: jobs, isLoading } = useQuery({
    queryKey: ['repairs'],
    queryFn: api.getRepairJobs,
    refetchInterval: 10000,
  });

  return (
    <div>
      <div className="page-header flex justify-between items-center">
        <div>
          <h1 className="page-title">Prompt Repair</h1>
          <p className="page-subtitle">PRISM simulation + Google DeepMind OPRO automated prompt optimization</p>
        </div>
        <button id="btn-trigger-repair" className="btn btn-primary" onClick={() => setShowTrigger(true)}>✦ New Repair Job</button>
      </div>

      {/* How it works */}
      <div className="card mb-lg">
        <div className="card-body">
          <div style={{ display: 'flex', gap: 'var(--space-lg)', flexWrap: 'wrap' }}>
            {[
              { step: '01', title: 'Error Extraction', desc: 'Parses failure transcripts and tool call mismatches from failing evaluation runs' },
              { step: '02', title: 'OPRO Meta-Prompt', desc: 'Compiles objective, 20 historical prompts ranked by accuracy, and 3 training exemplars' },
              { step: '03', title: 'Candidate Generation', desc: 'LLM generates 8 mutated system prompt variants using diverse repair strategies' },
              { step: '04', title: 'PRISM Simulation', desc: 'Each candidate is tested at temperature=0 against the failing dataset in parallel' },
              { step: '05', title: 'Auto-Commit', desc: 'First candidate achieving 100% pass rate is auto-committed to Git and triggers CI' },
            ].map(s => (
              <div key={s.step} style={{ flex: '1', minWidth: 160 }}>
                <div style={{ fontSize: 10, fontWeight: 800, color: 'var(--brand-primary)', letterSpacing: 1 }}>STEP {s.step}</div>
                <div style={{ fontWeight: 700, fontSize: 13, marginTop: 4, marginBottom: 4 }}>{s.title}</div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', lineHeight: 1.6 }}>{s.desc}</div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {isLoading ? (
        <div style={{ display: 'flex', justifyContent: 'center', padding: 'var(--space-2xl)' }}><div className="spinner" style={{ width: 32, height: 32 }} /></div>
      ) : (
        <div className="card">
          <div className="table-container">
            <table>
              <thead>
                <tr>
                  <th>Job ID</th>
                  <th>Status</th>
                  <th>Iterations</th>
                  <th>Winner Found</th>
                  <th>Git Commit</th>
                  <th>Created</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {jobs?.map(job => (
                  <tr key={job.id}>
                    <td className="font-mono" style={{ color: 'var(--text-muted)' }}>{job.id.substring(0, 12)}...</td>
                    <td><RepairStatusBadge status={job.status} /></td>
                    <td style={{ fontWeight: 600 }}>{job.iterations}</td>
                    <td>
                      {job.winning_prompt ? (
                        <span className="badge badge-success">✓ Yes</span>
                      ) : (
                        <span className="badge badge-neutral">—</span>
                      )}
                    </td>
                    <td className="font-mono" style={{ color: 'var(--brand-accent)' }}>{job.git_commit_hash?.substring(0, 8) || '—'}</td>
                    <td className="text-muted text-sm">{job.created_at ? format(new Date(job.created_at), 'MMM d, HH:mm') : '—'}</td>
                    <td>
                      <button id={`btn-view-repair-${job.id.substring(0, 8)}`} className="btn btn-secondary btn-sm" onClick={() => setSelectedJobId(job.id)}>
                        View Details
                      </button>
                    </td>
                  </tr>
                ))}
                {!jobs?.length && (
                  <tr>
                    <td colSpan={7}>
                      <div className="empty-state">
                        <div className="empty-state-icon">✦</div>
                        <div className="empty-state-title">No repair jobs yet</div>
                        <div className="empty-state-desc">Trigger a repair when an evaluation run shows regressions</div>
                      </div>
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {showTrigger && <TriggerRepairModal onClose={() => setShowTrigger(false)} onSuccess={() => qc.invalidateQueries(['repairs'])} />}
      {selectedJobId && <JobDetail jobId={selectedJobId} onClose={() => setSelectedJobId(null)} />}
    </div>
  );
}
