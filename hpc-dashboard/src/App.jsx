import { useEffect, useState } from 'react';
import './App.css';

const API = `${window.location.protocol}//${window.location.hostname}:8000`;

export default function App() {
  const [nodes, setNodes] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [approvals, setApprovals] = useState([]);
  const [rcas, setRcas] = useState([]);
  const [executions, setExecutions] = useState([]);
  const [busy, setBusy] = useState(false);
  const [banner, setBanner] = useState(null);

  const refreshAll = async () => {
    try {
      const [n, j, a, r, e] = await Promise.all([
        fetch(`${API}/api/v1/nodes`).then(res => res.json()),
        fetch(`${API}/api/v1/jobs`).then(res => res.json()),
        fetch(`${API}/api/v1/approvals`).then(res => res.json()),
        fetch(`${API}/api/v1/rca-reports`).then(res => res.json()),
        fetch(`${API}/api/v1/executions`).then(res => res.json()),
      ]);
      setNodes(Array.isArray(n) ? n : []);
      setJobs(Array.isArray(j) ? j : []);
      setApprovals(Array.isArray(a) ? a : []);
      setRcas(Array.isArray(r) ? r : []);
      setExecutions(Array.isArray(e) ? e : []);
    } catch (err) {
      console.error(err);
    }
  };

  useEffect(() => {
    refreshAll();
    const t = setInterval(refreshAll, 5000);
    return () => clearInterval(t);
  }, []);

  const formatMessage = (label, data) => {
    if (data.synced_nodes !== undefined) return `Inventory synchronized: ${data.synced_nodes} hybrid cluster nodes verified.`;
    if (data.synced_jobs !== undefined) return `Scheduler queue synchronized: ${data.synced_jobs} batch workload records updated.`;
    if (data.new_incidents !== undefined) {
      return data.new_incidents.length === 0
        ? 'Diagnostic sweep complete: All active compute nodes operating within normal baselines.'
        : `Diagnostic sweep complete: ${data.new_incidents.length} new anomaly incident(s) queued for root-cause analysis.`;
    }
    if (data.approval_status === 'APPROVED') return `Remediation authorized for Approval #${data.approval_id}. Playbook execution completed.`;
    if (data.approval_status === 'REJECTED') return `Remediation request #${data.approval_id} dismissed by operator.`;
    return `${label} completed successfully.`;
  };

  const triggerAction = async (url, label) => {
    setBusy(true);
    setBanner({ type: 'info', text: `Executing ${label}...` });
    try {
      const res = await fetch(`${API}${url}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ comment: 'Authorized via HybridHPC Autopilot Operations Console' })
      });
      const data = await res.json();
      setBanner({ type: 'success', text: formatMessage(label, data) });
      await refreshAll();
    } catch (e) {
      setBanner({ type: 'error', text: `Operation failed: ${e.message}` });
    }
    setBusy(false);
  };

  const pendingApprovals = approvals.filter(a => a.approval_status === 'PENDING');
  const onlineNodes = nodes.filter(n => ['HEALTHY', 'IDLE', 'ALLOCATED'].includes((n.health_status || '').toUpperCase())).length;
  const successRuns = executions.filter(e => e.execution_status === 'SUCCESS').length;

  return (
    <div className="app-shell">
      <nav className="navbar">
        <div className="brand">
          <div className="logo-mark">A</div>
          <div>
            <div className="brand-row">
              <span className="brand-title">HybridHPC Autopilot</span>
              <span className="product-tag">Automated Cluster Monitoring &amp; Troubleshooting System</span>
            </div>
            <div className="brand-meta">Hybrid Control Plane • AWS Sydney (ap-southeast-2) &amp; Pune Edge • WireGuard Mesh</div>
          </div>
        </div>
        <div className="nav-actions">
          <button className="btn-secondary" disabled={busy} onClick={() => triggerAction('/api/v1/sync/nodes', 'Node Inventory Sync')}>
            Sync Inventory
          </button>
          <button className="btn-secondary" disabled={busy} onClick={() => triggerAction('/api/v1/sync/jobs', 'Workload Queue Sync')}>
            Sync Workloads
          </button>
          <button className="btn-primary" disabled={busy} onClick={() => triggerAction('/api/v1/ai/run-cycle', 'System Diagnostic Scan')}>
            Run Diagnostic Scan
          </button>
        </div>
      </nav>

      <main className="main-content">
        {banner && (
          <div className={`alert-banner ${banner.type}`}>
            <span>{banner.text}</span>
            <button className="banner-close" onClick={() => setBanner(null)}>×</button>
          </div>
        )}

        <div className="kpi-grid">
          <div className="kpi-card">
            <span className="kpi-label">Active Cluster Nodes</span>
            <span className="kpi-value">{onlineNodes} / {nodes.length}</span>
            <span className="kpi-sub">Cloud Burst &amp; Edge Partitions</span>
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Pending Authorizations</span>
            <span className={`kpi-value ${pendingApprovals.length > 0 ? 'text-amber' : 'text-green'}`}>
              {pendingApprovals.length}
            </span>
            <span className="kpi-sub">Human-in-the-Loop Policy Gate</span>
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Verified Remediations</span>
            <span className="kpi-value">{successRuns}</span>
            <span className="kpi-sub">Idempotent Playbook Runs</span>
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Tracked Batch Jobs</span>
            <span className="kpi-value">{jobs.length}</span>
            <span className="kpi-sub">Slurm Workload Accounting</span>
          </div>
        </div>

        <section className={`panel ${pendingApprovals.length > 0 ? 'panel-alert' : ''}`}>
          <div className="panel-header">
            <div>
              <h2>Remediation Authorization Queue</h2>
              <p className="panel-desc">High-impact infrastructure actions require explicit operator sign-off prior to execution.</p>
            </div>
            <span className={`pill ${pendingApprovals.length > 0 ? 'pill-amber' : 'pill-green'}`}>
              {pendingApprovals.length} Awaiting Review
            </span>
          </div>

          {pendingApprovals.length === 0 ? (
            <div className="empty-state">
              All cluster partitions are operating within policy thresholds. Low-risk anomalies are remediated autonomously.
            </div>
          ) : (
            pendingApprovals.map(req => (
              <div key={req.approval_id} className="approval-item">
                <div className="approval-details">
                  <div className="approval-meta">
                    <span className="pill pill-amber">HIGH IMPACT • INCIDENT #{req.incident_id}</span>
                    <span className="timestamp">Request ID #{req.approval_id}</span>
                  </div>
                  <h3>{req.requested_action}</h3>
                  <p>{req.comment}</p>
                </div>
                <div className="approval-actions">
                  <button className="btn-approve" disabled={busy} onClick={() => triggerAction(`/api/v1/approvals/${req.approval_id}/approve`, `Approval #${req.approval_id}`)}>
                    Approve &amp; Execute
                  </button>
                  <button className="btn-reject" disabled={busy} onClick={() => triggerAction(`/api/v1/approvals/${req.approval_id}/reject`, `Rejection #${req.approval_id}`)}>
                    Dismiss
                  </button>
                </div>
              </div>
            ))
          )}
        </section>

        <div className="split-grid">
          <section className="panel">
            <div className="panel-header">
              <h2>Compute &amp; Control Infrastructure</h2>
              <span className="panel-count">{nodes.length} Nodes</span>
            </div>
            <table>
              <thead>
                <tr><th>Hostname</th><th>Tier</th><th>Private Mesh IP</th><th>Operational State</th></tr>
              </thead>
              <tbody>
                {nodes.map(n => {
                  const healthy = ['HEALTHY', 'IDLE', 'ALLOCATED'].includes((n.health_status || '').toUpperCase());
                  return (
                    <tr key={n.node_id}>
                      <td className="font-semibold">{n.node_name}</td>
                      <td>{n.environment === 'AWS' ? 'Cloud Burst' : 'On-Premise Edge'}</td>
                      <td><code className="mono-badge">{n.ip_address}</code></td>
                      <td>
                        <span className={`pill ${healthy ? 'pill-green' : 'pill-muted'}`}>
                          {n.health_status === 'DRAIN' ? 'STANDBY (DRAINED)' : n.health_status}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </section>

          <section className="panel">
            <div className="panel-header">
              <h2>Automated Remediation Audit Log</h2>
              <span className="panel-count">{executions.length} Executions</span>
            </div>
            <table>
              <thead>
                <tr><th>Run ID</th><th>Remediation Playbook</th><th>Incident</th><th>Verification</th></tr>
              </thead>
              <tbody>
                {executions.slice(0, 6).map(ex => (
                  <tr key={ex.execution_id}>
                    <td className="mono-text">RUN-{String(ex.execution_id).padStart(4, '0')}</td>
                    <td><code className="mono-badge">{ex.playbook_name}</code></td>
                    <td>INC-{String(ex.incident_id).padStart(4, '0')}</td>
                    <td>
                      <span className={`pill ${ex.execution_status === 'SUCCESS' ? 'pill-green' : 'pill-red'}`}>
                        {ex.execution_status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </div>

        <section className="panel">
          <div className="panel-header">
            <h2>Root Cause Analysis (RCA) Knowledge Base</h2>
            <span className="panel-count">{rcas.length} Reports</span>
          </div>
          <table>
            <thead>
              <tr><th>Report ID</th><th>Incident</th><th>Diagnostic Engine</th><th>Remediation Plan</th><th>Root Cause Assessment</th></tr>
            </thead>
            <tbody>
              {rcas.slice(0, 8).map(r => (
                <tr key={r.rca_id}>
                  <td className="mono-text">RCA-{String(r.rca_id).padStart(4, '0')}</td>
                  <td>INC-{String(r.incident_id).padStart(4, '0')}</td>
                  <td><code className="mono-badge">{r.ai_model}</code></td>
                  <td><code className="mono-badge">{r.recommended_action}</code></td>
                  <td className="rca-text">{r.root_cause}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>

        <section className="panel">
          <div className="panel-header">
            <h2>HPC Batch Workload Telemetry</h2>
            <span className="panel-count">Latest {Math.min(jobs.length, 8)} of {jobs.length}</span>
          </div>
          <table>
            <thead>
              <tr><th>Job ID</th><th>Workload Name</th><th>Target Partition</th><th>Execution State</th><th>Exit Code</th></tr>
            </thead>
            <tbody>
              {jobs.slice(0, 8).map(j => (
                <tr key={j.job_id}>
                  <td className="mono-text">#{j.job_id}</td>
                  <td className="font-semibold">{j.job_name}</td>
                  <td>{j.partition_name}</td>
                  <td>
                    <span className={`pill ${j.job_state === 'COMPLETED' ? 'pill-green' : 'pill-amber'}`}>
                      {j.job_state}
                    </span>
                  </td>
                  <td className="mono-text">{j.exit_code}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </main>
    </div>
  );
}
