// API client with base URL config
const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000';

async function request(path, options = {}) {
  const url = `${API_BASE}/api/v1${path}`;
  const response = await fetch(url, {
    headers: {
      'Content-Type': 'application/json',
      ...options.headers,
    },
    ...options,
  });
  
  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: 'Request failed' }));
    throw new Error(error.detail || `HTTP ${response.status}`);
  }
  
  return response.json();
}

export const api = {
  // Health
  health: () => fetch(`${API_BASE}/health`).then(r => r.json()),
  summary: () => request('/metrics/summary'),

  // Pipelines
  getPipelines: () => request('/pipelines'),
  createPipeline: (data) => request('/pipelines', { method: 'POST', body: JSON.stringify(data) }),
  getPipeline: (id) => request(`/pipelines/${id}`),
  createPipelineVersion: (pipelineId, data) =>
    request(`/pipelines/${pipelineId}/versions`, { method: 'POST', body: JSON.stringify(data) }),
  getPipelineVersions: (pipelineId) => request(`/pipelines/${pipelineId}/versions`),

  // Datasets
  getDatasets: () => request('/datasets'),
  createDataset: (data) => request('/datasets', { method: 'POST', body: JSON.stringify(data) }),
  getDataset: (id) => request(`/datasets/${id}`),
  addGoldens: (datasetId, goldens) =>
    request(`/datasets/${datasetId}/goldens`, { method: 'POST', body: JSON.stringify(goldens) }),
  getGoldens: (datasetId) => request(`/datasets/${datasetId}/goldens`),
  generateSynthetic: (datasetId, data) =>
    request(`/datasets/${datasetId}/generate`, { method: 'POST', body: JSON.stringify(data) }),

  // Evaluations
  getEvaluations: (params = {}) => {
    const qs = new URLSearchParams(params).toString();
    return request(`/evaluations${qs ? `?${qs}` : ''}`);
  },
  triggerEvaluation: (data) => request('/evaluations', { method: 'POST', body: JSON.stringify(data) }),
  getEvaluation: (id) => request(`/evaluations/${id}`),
  getEvaluationResults: (id) => request(`/evaluations/${id}/results`),

  // Canary
  getCanaryDeployments: () => request('/canary'),
  promoteCanary: (data) => request('/canary/promote', { method: 'POST', body: JSON.stringify(data) }),
  rollbackCanary: (id, reason) =>
    request(`/canary/${id}/rollback?reason=${encodeURIComponent(reason)}`, { method: 'POST' }),
  runGate: (data) => request('/canary/gate', { method: 'POST', body: JSON.stringify(data) }),

  // Metrics
  getDashboardMetrics: (params = {}) => {
    const qs = new URLSearchParams(params).toString();
    return request(`/metrics/dashboard${qs ? `?${qs}` : ''}`);
  },
  getAlerts: () => request('/metrics/alerts'),
  resolveAlert: (id) => request(`/metrics/alerts/${id}/resolve`, { method: 'POST' }),

  // Repairs
  getRepairJobs: () => request('/repairs'),
  triggerRepair: (data) => request('/repairs/trigger', { method: 'POST', body: JSON.stringify(data) }),
  getRepairJob: (id) => request(`/repairs/${id}`),

  // Traces
  ingestTrace: (data) => request('/traces/ingest', { method: 'POST', body: JSON.stringify(data) }),
};
