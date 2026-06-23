import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import { format } from 'date-fns';

export default function Pipelines() {
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState({ name: '', description: '' });
  const qc = useQueryClient();

  const { data: pipelines, isLoading } = useQuery({
    queryKey: ['pipelines'],
    queryFn: api.getPipelines,
    refetchInterval: 30000,
  });

  const mutation = useMutation({
    mutationFn: api.createPipeline,
    onSuccess: () => { qc.invalidateQueries(['pipelines']); setShowCreate(false); setForm({ name: '', description: '' }); },
  });

  return (
    <div>
      <div className="page-header flex justify-between items-center">
        <div>
          <h1 className="page-title">Pipelines</h1>
          <p className="page-subtitle">Manage AI pipeline registrations and version history</p>
        </div>
        <button id="btn-create-pipeline" className="btn btn-primary" onClick={() => setShowCreate(true)}>⊙ New Pipeline</button>
      </div>

      {showCreate && (
        <div className="card mb-lg">
          <div className="card-header">
            <span className="card-title">Register Pipeline</span>
            <button className="btn btn-secondary btn-sm" onClick={() => setShowCreate(false)}>✕</button>
          </div>
          <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-md)' }}>
            <div>
              <label style={{ fontSize: 12, color: 'var(--text-muted)', display: 'block', marginBottom: 6 }}>Pipeline Name</label>
              <input id="pipeline-name" className="input" placeholder="e.g. customer-support-agent" value={form.name} onChange={e => setForm(f => ({ ...f, name: e.target.value }))} />
            </div>
            <div>
              <label style={{ fontSize: 12, color: 'var(--text-muted)', display: 'block', marginBottom: 6 }}>Description</label>
              <input id="pipeline-description" className="input" placeholder="Optional description..." value={form.description} onChange={e => setForm(f => ({ ...f, description: e.target.value }))} />
            </div>
            <div className="flex gap-sm" style={{ justifyContent: 'flex-end' }}>
              <button className="btn btn-secondary" onClick={() => setShowCreate(false)}>Cancel</button>
              <button id="btn-confirm-create-pipeline" className="btn btn-primary" disabled={!form.name || mutation.isPending} onClick={() => mutation.mutate(form)}>
                {mutation.isPending ? 'Creating...' : '⊙ Create Pipeline'}
              </button>
            </div>
          </div>
        </div>
      )}

      {isLoading ? (
        <div style={{ display: 'flex', justifyContent: 'center', padding: 'var(--space-2xl)' }}><div className="spinner" style={{ width: 32, height: 32 }} /></div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-md)' }}>
          {pipelines?.map(pipeline => (
            <PipelineCard key={pipeline.id} pipeline={pipeline} />
          ))}
          {!pipelines?.length && (
            <div className="card">
              <div className="empty-state">
                <div className="empty-state-icon">⊙</div>
                <div className="empty-state-title">No pipelines registered</div>
                <div className="empty-state-desc">Register your first AI pipeline to start tracking versions</div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function PipelineCard({ pipeline }) {
  const [expanded, setExpanded] = useState(false);
  const [showAddVersion, setShowAddVersion] = useState(false);
  const [vForm, setVForm] = useState({ version_hash: '', prompt_template: '', model_configuration: '{"model":"gpt-4o-mini","temperature":0,"max_tokens":1024}', is_baseline: false });
  const qc = useQueryClient();

  const { data: versions } = useQuery({
    queryKey: ['versions', pipeline.id],
    queryFn: () => api.getPipelineVersions(pipeline.id),
    enabled: expanded,
  });

  const addVersion = useMutation({
    mutationFn: (data) => api.createPipelineVersion(pipeline.id, data),
    onSuccess: () => { qc.invalidateQueries(['versions', pipeline.id]); setShowAddVersion(false); },
  });

  return (
    <div className="card">
      <div className="card-header" style={{ cursor: 'pointer' }} onClick={() => setExpanded(!expanded)}>
        <div>
          <div style={{ fontWeight: 700, fontSize: 15 }}>{pipeline.name}</div>
          {pipeline.description && <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>{pipeline.description}</div>}
        </div>
        <div className="flex items-center gap-sm">
          <span className="badge badge-neutral">{pipeline.versions?.length ?? 0} versions</span>
          <span style={{ fontSize: 16, color: 'var(--text-muted)' }}>{expanded ? '▲' : '▼'}</span>
        </div>
      </div>

      {expanded && (
        <div className="card-body">
          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 'var(--space-md)', alignItems: 'center' }}>
            <span style={{ fontSize: 13, fontWeight: 600 }}>Versions</span>
            <button id={`btn-add-version-${pipeline.id.substring(0, 8)}`} className="btn btn-secondary btn-sm" onClick={() => setShowAddVersion(!showAddVersion)}>+ Add Version</button>
          </div>

          {showAddVersion && (
            <div style={{ padding: 'var(--space-md)', marginBottom: 'var(--space-md)', background: 'var(--bg-glass)', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-sm)' }}>
                <input id="version-hash" className="input" placeholder="Version hash (or 'auto')" value={vForm.version_hash} onChange={e => setVForm(f => ({ ...f, version_hash: e.target.value }))} />
                <textarea id="version-prompt" className="input" rows={4} placeholder="System prompt template..." value={vForm.prompt_template} onChange={e => setVForm(f => ({ ...f, prompt_template: e.target.value }))} style={{ resize: 'vertical' }} />
                <input id="version-config" className="input" placeholder='Model config JSON' value={vForm.model_configuration} onChange={e => setVForm(f => ({ ...f, model_configuration: e.target.value }))} />
                <div className="flex gap-sm items-center">
                  <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, cursor: 'pointer' }}>
                    <input type="checkbox" checked={vForm.is_baseline} onChange={e => setVForm(f => ({ ...f, is_baseline: e.target.checked }))} />
                    Set as baseline
                  </label>
                  <button id="btn-save-version" className="btn btn-primary btn-sm" style={{ marginLeft: 'auto' }} disabled={!vForm.prompt_template || addVersion.isPending} onClick={() => {
                    try {
                      addVersion.mutate({ ...vForm, model_configuration: JSON.parse(vForm.model_configuration) });
                    } catch { alert('Invalid JSON in model configuration'); }
                  }}>
                    Save Version
                  </button>
                </div>
              </div>
            </div>
          )}

          <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-sm)' }}>
            {versions?.map(v => (
              <div key={v.id} style={{ padding: 'var(--space-md)', background: 'var(--bg-glass)', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
                <div className="flex justify-between items-center">
                  <div className="font-mono" style={{ color: 'var(--brand-accent)', fontSize: 13 }}>{v.version_hash.substring(0, 16)}...</div>
                  <div className="flex gap-sm">
                    {v.is_baseline && <span className="badge badge-success">baseline</span>}
                    {v.is_canary && <span className="badge badge-warning">canary</span>}
                    <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>{v.created_at ? format(new Date(v.created_at), 'MMM d, HH:mm') : ''}</span>
                  </div>
                </div>
                <div className="code-block" style={{ marginTop: 8, fontSize: 11, maxHeight: 60, overflow: 'hidden' }}>
                  {v.prompt_template.substring(0, 200)}...
                </div>
                <div style={{ marginTop: 8, fontSize: 11, color: 'var(--text-muted)' }}>
                  Model: {v.model_configuration?.model} · Temp: {v.model_configuration?.temperature}
                </div>
              </div>
            ))}
            {versions?.length === 0 && (
              <div style={{ textAlign: 'center', padding: 'var(--space-lg)', color: 'var(--text-muted)', fontSize: 13 }}>
                No versions yet — add your first prompt version above
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
