import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import { format } from 'date-fns';

function TypeBadge({ type }) {
  const map = { golden: 'success', edge_case: 'warning', adversarial: 'danger', synthetic: 'info' };
  return <span className={`badge badge-${map[type] || 'neutral'}`}>{type?.replace('_', ' ')}</span>;
}

function CreateDatasetModal({ onClose, onSuccess }) {
  const [form, setForm] = useState({ name: '', version: '1.0', dataset_type: 'golden', description: '' });
  const mutation = useMutation({
    mutationFn: api.createDataset,
    onSuccess: () => { onSuccess(); onClose(); },
  });
  return (
    <div style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.7)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000, backdropFilter: 'blur(4px)' }}>
      <div className="card" style={{ width: 460 }}>
        <div className="card-header">
          <span className="card-title">◈ Create Dataset</span>
          <button className="btn btn-secondary btn-sm" onClick={onClose}>✕</button>
        </div>
        <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-md)' }}>
          {[
            { label: 'Name', key: 'name', placeholder: 'e.g. production-golden-v1' },
            { label: 'Version', key: 'version', placeholder: 'e.g. 1.0' },
            { label: 'Description', key: 'description', placeholder: 'Optional description...' },
          ].map(f => (
            <div key={f.key}>
              <label style={{ fontSize: 12, color: 'var(--text-muted)', display: 'block', marginBottom: 6 }}>{f.label}</label>
              <input id={`dataset-form-${f.key}`} className="input" placeholder={f.placeholder} value={form[f.key]} onChange={e => setForm(p => ({ ...p, [f.key]: e.target.value }))} />
            </div>
          ))}
          <div>
            <label style={{ fontSize: 12, color: 'var(--text-muted)', display: 'block', marginBottom: 6 }}>Type</label>
            <select id="dataset-form-type" className="input" value={form.dataset_type} onChange={e => setForm(p => ({ ...p, dataset_type: e.target.value }))}>
              {['golden', 'edge_case', 'adversarial', 'synthetic'].map(t => <option key={t} value={t}>{t.replace('_', ' ')}</option>)}
            </select>
          </div>
          {mutation.isError && <div className="alert-banner danger">{mutation.error?.message}</div>}
          <div className="flex gap-sm" style={{ justifyContent: 'flex-end' }}>
            <button className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button id="btn-confirm-create-dataset" className="btn btn-primary" disabled={!form.name || mutation.isPending} onClick={() => mutation.mutate(form)}>
              {mutation.isPending ? 'Creating...' : '◈ Create Dataset'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

function DatasetDetail({ datasetId, onClose }) {
  const { data: dataset } = useQuery({ queryKey: ['dataset', datasetId], queryFn: () => api.getDataset(datasetId) });
  const { data: goldens } = useQuery({ queryKey: ['goldens', datasetId], queryFn: () => api.getGoldens(datasetId) });
  const [newInput, setNewInput] = useState('');
  const [newExpected, setNewExpected] = useState('');
  const qc = useQueryClient();
  const addMutation = useMutation({
    mutationFn: (data) => api.addGoldens(datasetId, data),
    onSuccess: () => { qc.invalidateQueries(['goldens', datasetId]); setNewInput(''); setNewExpected(''); },
  });

  return (
    <div style={{ position: 'fixed', top: 0, right: 0, bottom: 0, width: 600, background: 'var(--bg-surface)', borderLeft: '1px solid var(--border-medium)', zIndex: 200, overflowY: 'auto', display: 'flex', flexDirection: 'column' }}>
      <div style={{ padding: 'var(--space-lg)', borderBottom: '1px solid var(--border-subtle)', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div>
          <div style={{ fontWeight: 700, fontSize: 15 }}>{dataset?.name}</div>
          <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>v{dataset?.version} · {goldens?.length ?? 0} cases</div>
        </div>
        <button className="btn btn-secondary btn-sm" onClick={onClose}>✕</button>
      </div>

      {/* Add golden */}
      <div style={{ padding: 'var(--space-md)', borderBottom: '1px solid var(--border-subtle)', background: 'var(--bg-glass)' }}>
        <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 'var(--space-sm)', color: 'var(--text-secondary)' }}>Add Test Case</div>
        <textarea id="golden-input" className="input" rows={2} placeholder='Input text or JSON, e.g. {"text": "What is the capital of France?"}' value={newInput} onChange={e => setNewInput(e.target.value)} style={{ marginBottom: 'var(--space-sm)', resize: 'vertical' }} />
        <input id="golden-expected" className="input" placeholder="Expected output (optional)" value={newExpected} onChange={e => setNewExpected(e.target.value)} style={{ marginBottom: 'var(--space-sm)' }} />
        <button
          id="btn-add-golden"
          className="btn btn-primary btn-sm"
          disabled={!newInput || addMutation.isPending}
          onClick={() => addMutation.mutate([{ input_payload: (() => { try { return JSON.parse(newInput); } catch { return { text: newInput }; } })(), expected_output: newExpected || null }])}
        >
          + Add Case
        </button>
      </div>

      <div style={{ flex: 1, overflow: 'auto', padding: 'var(--space-md)' }}>
        {goldens?.map((g, i) => (
          <div key={g.id} style={{ padding: 'var(--space-md)', marginBottom: 'var(--space-sm)', background: 'var(--bg-card)', border: '1px solid var(--border-subtle)', borderRadius: 'var(--radius-sm)' }}>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>Case #{i + 1} · <span className="badge badge-neutral">{g.source}</span></div>
            <div className="code-block" style={{ fontSize: 11 }}>{JSON.stringify(g.input_payload)}</div>
            {g.expected_output && (
              <div style={{ marginTop: 8, fontSize: 12, color: 'var(--brand-success)' }}>Expected: {g.expected_output}</div>
            )}
          </div>
        ))}
        {goldens?.length === 0 && (
          <div className="empty-state">
            <div className="empty-state-icon">◈</div>
            <div className="empty-state-title">No test cases yet</div>
            <div className="empty-state-desc">Add golden cases using the form above</div>
          </div>
        )}
      </div>
    </div>
  );
}

export default function Datasets() {
  const [showCreate, setShowCreate] = useState(false);
  const [selectedId, setSelectedId] = useState(null);
  const qc = useQueryClient();
  const { data: datasets, isLoading } = useQuery({ queryKey: ['datasets'], queryFn: api.getDatasets, refetchInterval: 30000 });

  return (
    <div>
      <div className="page-header flex justify-between items-center">
        <div>
          <h1 className="page-title">Dataset Manager</h1>
          <p className="page-subtitle">Golden sets, edge-case suites, and adversarial test collections</p>
        </div>
        <button id="btn-create-dataset" className="btn btn-primary" onClick={() => setShowCreate(true)}>◈ New Dataset</button>
      </div>

      {isLoading ? (
        <div style={{ display: 'flex', justifyContent: 'center', padding: 'var(--space-2xl)' }}><div className="spinner" style={{ width: 32, height: 32 }} /></div>
      ) : (
        <div className="grid-3">
          {datasets?.map(ds => (
            <div
              key={ds.id}
              className="card"
              style={{ cursor: 'pointer', transition: 'var(--transition-base)' }}
              onClick={() => setSelectedId(ds.id)}
              id={`dataset-card-${ds.id.substring(0, 8)}`}
            >
              <div className="card-body">
                <div className="flex justify-between items-center" style={{ marginBottom: 'var(--space-sm)' }}>
                  <TypeBadge type={ds.dataset_type} />
                  <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>v{ds.version}</span>
                </div>
                <div style={{ fontSize: 15, fontWeight: 700, marginBottom: 4 }}>{ds.name}</div>
                {ds.description && <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 'var(--space-sm)' }}>{ds.description}</div>}
                <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-sm)', marginTop: 'var(--space-md)', paddingTop: 'var(--space-md)', borderTop: '1px solid var(--border-subtle)' }}>
                  <span style={{ fontSize: 24, fontWeight: 800 }}>{ds.golden_count}</span>
                  <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>test cases</span>
                  <span style={{ marginLeft: 'auto', fontSize: 11, color: 'var(--text-muted)' }}>{ds.created_at ? format(new Date(ds.created_at), 'MMM d') : ''}</span>
                </div>
              </div>
            </div>
          ))}
          {!datasets?.length && (
            <div className="card" style={{ gridColumn: '1 / -1' }}>
              <div className="empty-state">
                <div className="empty-state-icon">◈</div>
                <div className="empty-state-title">No datasets yet</div>
                <div className="empty-state-desc">Create your first golden dataset to start evaluating</div>
              </div>
            </div>
          )}
        </div>
      )}

      {showCreate && <CreateDatasetModal onClose={() => setShowCreate(false)} onSuccess={() => qc.invalidateQueries(['datasets'])} />}
      {selectedId && <DatasetDetail datasetId={selectedId} onClose={() => setSelectedId(null)} />}
    </div>
  );
}
