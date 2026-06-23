import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import Sidebar from './components/Sidebar';
import Dashboard from './pages/Dashboard';
import Evaluations from './pages/Evaluations';
import Datasets from './pages/Datasets';
import Pipelines from './pages/Pipelines';
import CanaryGate from './pages/CanaryGate';
import PromptRepair from './pages/PromptRepair';
import './index.css';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10 * 1000,
      retry: 1,
    },
  },
});

// Simple placeholder pages
const Alerts = () => (
  <div>
    <div className="page-header"><h1 className="page-title">Alerts</h1><p className="page-subtitle">Safety, accuracy, latency, and cost regression alerts</p></div>
    <div className="card"><div className="empty-state"><div className="empty-state-icon">🔔</div><div className="empty-state-title">No active alerts</div><div className="empty-state-desc">Alerts will appear here when regressions are detected</div></div></div>
  </div>
);

const Traces = () => (
  <div>
    <div className="page-header"><h1 className="page-title">Traces</h1><p className="page-subtitle">OpenTelemetry span ingestion and violation detection</p></div>
    <div className="card">
      <div className="card-body">
        <div style={{ fontWeight: 600, marginBottom: 'var(--space-md)', color: 'var(--text-secondary)' }}>SDK Integration</div>
        <div className="code-block">
          {`# Install the SDK\npip install opentelemetry-api opentelemetry-sdk\n\n# Instrument your pipeline\nfrom opentelemetry import trace\n\n# Send trace to RegressGuard\nPOST http://localhost:8000/api/v1/traces/ingest\n{\n  "spans": [{\n    "pipeline_version_id": "your-version-uuid",\n    "input_text": "User query",\n    "output_text": "Model response",\n    "latency_ms": 250,\n    "input_tokens": 100,\n    "output_tokens": 50,\n    "token_cost": 0.002\n  }]\n}`}
        </div>
      </div>
    </div>
  </div>
);

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <div className="app-layout">
          <Sidebar />
          <main className="main-content">
            <Routes>
              <Route path="/" element={<Dashboard />} />
              <Route path="/alerts" element={<Alerts />} />
              <Route path="/evaluations" element={<Evaluations />} />
              <Route path="/datasets" element={<Datasets />} />
              <Route path="/pipelines" element={<Pipelines />} />
              <Route path="/canary" element={<CanaryGate />} />
              <Route path="/repairs" element={<PromptRepair />} />
              <Route path="/traces" element={<Traces />} />
            </Routes>
          </main>
        </div>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
