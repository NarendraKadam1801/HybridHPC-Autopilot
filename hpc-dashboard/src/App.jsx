import Insights from './Insights';
import { useEffect, useState } from 'react';
import {Delivery,Tiers,Fabric,Decision,useTelemetry,tone} from './Noc';
import './Mission.css';
import {useLive,LivePanel} from './Live';

const API = `${window.location.protocol}//${window.location.hostname}:8000`;



export default function App() {
  const [token,setToken]=useState(()=>sessionStorage.getItem('hpc-session'));
  const [verified,setVerified]=useState(false);
  useEffect(()=>{
    if(!token){setVerified(false);return}
    let live=true;
    fetch(API+'/api/v1/nodes',{headers:{Authorization:'Bearer '+token}}).then(r=>{
      if(!live)return;
      if(r.ok)setVerified(true);else reset();
    }).catch(()=>{if(live)reset()});
    return ()=>{live=false};
  },[token]);
  const [message,setMessage]=useState('');
  const [waiting,setWaiting]=useState(false);
  const reset=()=>{sessionStorage.removeItem('hpc-session');setToken(null)};
  async function login(event){
    event.preventDefault();
    const form=event.currentTarget;
    setWaiting(true);setMessage('');
    try {
      const response=await fetch(API+'/api/v1/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(new FormData(form)))});
      const data=await response.json();
      if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'Sign-in failed.');
      sessionStorage.setItem('hpc-session',data.token);
      setToken(data.token);
    }catch(e){setMessage(e.message)}finally{setWaiting(false)}
  }
  if(!token)return <section className="gate"><form onSubmit={login}>
    <strong>HybridHPC Autopilot</strong>
    <h1>Administrator sign in</h1>
    <p>Sign in to monitor the cluster and review repair requests.</p>
    <label>Username<input name="username" autoComplete="username" maxLength={64} required /></label>
    <label>Password<input name="password" type="password" maxLength={256} autoComplete="current-password" required /></label>
    {message&&<p role="alert">{message}</p>}
    <button disabled={waiting}>{waiting?'Signing in…':'Sign in'}</button>
  </form></section>
  if(!verified)return <section className="gate">Checking session…</section>;
  return <Console token={token} reset={reset}/>;
}

function Console({token,reset}) {
  const api=async(url,options={})=>{
    const res=await fetch(url,{signal:AbortSignal.timeout(30000),...options,cache:'no-store',headers:{...options.headers,Authorization:'Bearer '+token}});
    if(res.status===401||res.status===403){reset();throw Error('Session expired')}
    return res;
  };
  const logout=async()=>{try{await api(API+'/api/v1/logout',{method:'POST'})}finally{reset()}};

  const info=useTelemetry(api,API);
  const [choice,choose]=useState(null);
  const [nodes, setNodes] = useState([]);
  const [reports, setReports] = useState(null);
  const [jobs, setJobs] = useState([]);
  const feed=useLive(api,API+'/api/v1/live-incidents');
  const [rcas, setRcas] = useState([]);
  const [executions, setExecutions] = useState([]);

  const [busy, setBusy] = useState(false);
  const [banner, setBanner] = useState(null);

  const refreshAll = async () => {
    const health=api(API+'/api/v1/job-health', {cache:'no-store'}).then(res => res.json())
      .then(rows => setReports(Array.isArray(rows) ? rows : null)).catch(() => setReports(null));
    try {
      const [n, j] = await Promise.all([
        api(`${API}/api/v1/nodes`).then(res => res.json()),
        api(`${API}/api/v1/jobs`).then(res => res.json()),
      ]);
      const [r,e]=await Promise.all([
        api(`${API}/api/v1/rca-reports`).then(res => res.json()),
        api(`${API}/api/v1/executions`).then(res => res.json()),
      ]);
      setNodes(Array.isArray(n) ? n : []);
      setJobs(Array.isArray(j) ? j : []);

      setRcas(Array.isArray(r) ? r : []);
      setExecutions(Array.isArray(e) ? e : []);
    } catch (err) {
      console.error(err);
    } finally { await health; }
  };

  useEffect(() => {
    let stopped=false,t;
    async function tick(){
      if(!document.hidden) await refreshAll();
      if(!stopped)t=setTimeout(tick,5000);
    }
    tick();
    return ()=>{stopped=true;clearTimeout(t)};
  }, []);

  const formatMessage = (label, data) => {
    if (data.synced_nodes !== undefined) return `Inventory synchronized: ${data.verified??"—"}/${data.synced_nodes} verified.`;
    if (data.synced_jobs !== undefined) return `Scheduler queue synchronized: ${data.synced_jobs} batch workload records updated.`;
    if (data.new_incidents !== undefined) {
      return data.new_incidents.length === 0
        ? 'Diagnostic sweep complete: No new incidents. Check existing incidents and data freshness separately.'
        : `Diagnostic sweep complete: ${data.new_incidents.length} new anomaly incident(s) queued for root-cause analysis.`;
    }
    if (data.status === 'APPROVED') return `Request #${data.approval_id} approved. Execution: ${data.execution?.execution_status || 'unknown'}. Recovery remains unverified.`;
    if (data.status === 'REJECTED') return `Remediation request #${data.approval_id} dismissed by operator.`;
    return `${label} completed successfully.`;
  };

  const triggerAction = async (url, label) => {
    if(busy)return;
    setBusy(true);
    setBanner({ type: 'info', text: `Executing ${label}...` });
    try {
      const res = await api(`${API}${url}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({})
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Request failed');
      setBanner({ type: data.execution?.execution_status === 'FAILED' ? 'error' : 'success', text: formatMessage(label, data) });
      void refreshAll();
    } catch (e) {
      setBanner({ type: 'error', text: `Operation failed: ${e.message}` });
    }
    if(url.includes('/approvals/'))choose(null);
    setBusy(false);
  };

  const pendingApprovals = feed.pending;
  const parts=Object.values(info.fabric?.state||{});
  const count=key=>parts.length?parts.filter(([p])=>p===key).length:'—';
  return (
    <div className="app-shell">
      <nav className="navbar">
        <div className="brand"><svg width="34" height="34" viewBox="0 0 36 36" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2"><path d="M18 2 33 10v16l-15 8-15-8V10zM3 10l15 8 15-8M18 18v16M10 6l16 8v15M26 6l-16 8v15"/></svg>
          <div><strong>HybridHPC</strong><small>MISSION CONTROL</small></div></div>
        <div className="pulse">
          <span className={feed.status==='Live'?'green':'amber'}><svg width="29" height="15" viewBox="0 0 29 15" fill="none" stroke="currentColor" strokeWidth="1.7"><path d="M0 8h7l3-6 5 11 4-8 2 3h8"/></svg> Feed {feed.status}</span>
          <span title="Worker count by Slurm partition">2 partitions · Local {count('local-compute')} / Cloud {count('cloud-burst')}</span>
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
          <button onClick={logout}>Sign out</button>
        </div>
      </nav>
      <main className="main-content">
        <LivePanel feed={feed}/>
        {banner && (
          <div className={`alert-banner ${banner.type}`}>
            <span>{banner.text}</span>
            <button className="banner-close" onClick={() => setBanner(null)}>×</button>
          </div>
        )}

        <div className="overview"><div><small>SLURM / SYDNEY + PUNE</small><h1>Cluster overview</h1></div>
          <div><code>{Object.keys(info.nodes||{}).length}/4 reporting</code> · <code>{info.received?new Date(info.received).toISOString().slice(11,19)+' UTC':info.error?'Telemetry unavailable':'Connecting…'}</code></div></div>
        <Fabric info={info}/>
        <Tiers nodes={nodes} info={info}/>
        <Delivery info={info}/>
        <Insights info={info}/>
        {choice&&<Decision choice={choice} feed={feed} busy={busy} close={()=>choose(null)} send={()=>triggerAction(`/api/v1/approvals/${choice.req.approval_id}/${choice.action}`,choice.action+' #'+choice.req.approval_id)}/>}
        <section id="approval-queue" className={`panel ${pendingApprovals.length > 0 ? 'panel-alert' : ''}`}>
          <div className="panel-header">
            <div>
              <h2>Repair approvals</h2>
              <p className="panel-desc">High-impact infrastructure actions require explicit operator sign-off prior to execution.</p>
            </div>
            <span className={`pill ${pendingApprovals.length > 0 ? 'pill-amber' : 'pill-green'}`}>
              {pendingApprovals.length} Awaiting Review
            </span>
          </div>

          {pendingApprovals.length === 0 ? (
            <div className="empty-state">
              {feed.status==='Live'?'No repair requests awaiting approval.':'Checking for requests…'}
            </div>
          ) : (
            pendingApprovals.map(req => (
              <div key={req.approval_id} className="approval-item">
                <div className="approval-details">
                  <div className="approval-meta">
                    <span className="pill pill-amber">HIGH IMPACT • INCIDENT #{req.incident_id}</span>
                    <span className="timestamp">Request ID #{req.approval_id} · {Math.ceil((Date.parse(req.expires_at)-feed.now)/1000)}s left</span>
                  </div>
                  <h3>{req.requested_action}</h3>
                  <p>{req.comment}</p>
                </div>
                <div className="approval-actions">
                  <button className="btn-approve" disabled={busy||feed.status!=='Live'} onClick={() => choose({req,action:"approve"})}>
                    Approve &amp; Execute
                  </button>
                  <button className="btn-reject" disabled={busy||feed.status!=='Live'} onClick={() => choose({req,action:"reject"})}>
                    Reject
                  </button>
                </div>
              </div>
            ))
          )}
        </section>

        <div className="split-grid">
          <section className="panel">
            <div className="panel-header">
              <h2>Remediation audit</h2>
              <span className="panel-count">{executions.length} Executions</span>
            </div>
            <div className="scroll"><table>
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
                      <span className={`pill ${tone(ex.execution_status)}`}>
                        {ex.execution_status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          </section>
        </div>

        <section className="panel">
          <div className="panel-header">
            <h2>Root cause analysis</h2>
            <span className="panel-count">{rcas.length} Reports</span>
          </div>
          <div className="scroll"><table>
            <thead>
              <tr><th>Report ID</th><th>Incident</th><th>Diagnostic Engine</th><th>Remediation Plan</th><th>Root Cause Assessment</th></tr>
            </thead>
            <tbody>
              {rcas.slice(0, 8).map(r => (
                <tr key={r.rca_id}>
                  <td className="mono-text">RCA-{String(r.rca_id).padStart(4, '0')}</td>
                  <td>INC-{String(r.incident_id).padStart(4, '0')}</td>
                  <td><code className="violet">{r.ai_model}</code></td>
                  <td><code className="mono-badge">{r.recommended_action}</code></td>
                  <td className="rca-text">{r.root_cause}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        </section>

        <section className="panel">
          <div className="panel-header">
            <h2>Job diagnostics</h2>
            <span className="panel-count">Slurm accounting · updated every 2 min</span>
          </div>
          {!reports ? <p>Accounting feed unavailable</p> : !reports.length ? <p>No completed jobs yet</p> :
          <div style={{overflowX:'auto'}}><div className="scroll"><table>
            <thead><tr><th>Job</th><th>State / exit</th><th>Runtime</th><th>CPU used</th><th>Peak task RSS</th><th>Next check</th></tr></thead>
            <tbody>{reports.slice(0,20).map(row =>
              <tr key={row.id + row.end}>
                <td className="mono-text">#{row.id}</td>
                <td><span className={'pill ' + tone(row.state)}>{row.state}</span> {row.code}</td>
                <td>{row.elapsed}s</td>
                <td title="Share of allocated CPU time">{row.cpu == null ? '—' : row.cpu+'%'}</td>
                <td>{row.peak == null ? '—' : row.peak+' MiB'}</td>
                <td style={{whiteSpace:'normal',maxWidth:380}}>{row.advice || '—'}
                  {row.ai && <div><strong className="violet">AI suggestion · </strong>{row.ai}</div>}</td>
              </tr>)}</tbody>
          </table></div></div>}
        </section>

        <section className="panel">
          <div className="panel-header">
            <h2>Batch workloads</h2>
            <span className="panel-count">Latest {Math.min(jobs.length, 8)} of {jobs.length}</span>
          </div>
          <div className="scroll"><table>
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
                    <span className={`pill ${tone(j.job_state)}`}>
                      {j.job_state}
                    </span>
                  </td>
                  <td className="mono-text">{j.exit_code}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        </section>
      </main>
    </div>
  );
}
