import os, httpx
import numpy as np
from sklearn.ensemble import IsolationForest
from sqlalchemy.orm import Session
from app.models.tables import ClusterNode, Incident, AnomalyDetection

PROM_URL = os.getenv("PROMETHEUS_URL", "http://127.0.0.1:9090")

IP_TO_HOST = {
    "192.0.2.10": "cloud-master",
    "192.0.2.11": "cloud-worker1",
    "192.0.2.12": "local-node1",
    "192.0.2.13": "local-node2",
}


"""Require persistent, independent evidence before escalating ambiguous readings."""
import subprocess,math,time

def command(*args):
    try:return subprocess.check_output(args,text=True,timeout=4,stderr=subprocess.DEVNULL).strip()
    except (OSError,subprocess.SubprocessError):return ''

def job_progress(host):
    rows=command('squeue','-h','-w',host,'-t','RUNNING','-o','%i|%N|%S').splitlines()
    if len(rows)!=1:return None
    job,sep,rest=rows[0].partition('|')
    if not sep or not job.isdigit() or not rest.startswith(host+'|'):return None
    stats=command('sstat','-a','-n','-P','-j',job,'-o','JobID,AveCPU,AveDiskRead,AveDiskWrite')
    steps=[]
    for line in stats.splitlines():
        parts=line.split('|')
        if len(parts)!=4 or not parts[0].startswith(job+'.') or not all(parts[1:]):return None
        if parts[0]!=job+'.extern':steps.append(line)
    return [rows[0],*sorted(steps)] if steps else None

def sustained(f,history,seconds,predicate):
    last=f['sample']
    if not predicate(f):return False
    for prev in history:
        ts=prev.get('sample')
        if not ts or ts>last or last-ts>65 or not predicate(prev):return False
        if f['sample']-ts>=seconds:return True
        last=ts
    return False

def classify(host,f,history):
    def down(x):return x.get('scheduler') in ('down','down*','idle*','alloc*','mix*','unk*')
    def high(x):return x.get('load1',0)>5
    def stall(x):return x.get('cpu_used_pct',100)<2 and x.get('progress')==f.get('progress') and x.get('scheduler')=='alloc'
    if host!='cloud-master' and sustained(f,history,30,down):
        return 'SLURM_NODE_UNAVAILABLE','LOW',f"Repeated Slurm state {f['scheduler']} on {host}, confirmed by sinfo and exporter."
    if f['disk_used_pct']>85:return 'DISK_SPACE_CRITICAL','LOW',f"Root disk usage on {host} is {f['disk_used_pct']}% (>85%)."
    if f['mem_used_pct']>90:return 'MEMORY_PRESSURE_OOM_RISK','HIGH',f"Memory usage on {host} is {f['mem_used_pct']}% (>90%)."
    if f.get('progress') and sustained(f,history,300,stall):
        jid=f['progress'][0].split('|')[0]
        return 'ZOMBIE_HUNG_JOB','LOW',f"Possible stalled job {jid} on {host}: low CPU and unchanged step CPU and I/O for 5 minutes. Check expected waits manually."
    if sustained(f,history,90,high):
        return 'COMPUTE_OVERLOAD_ANOMALY','HIGH',f"Sustained load1 above 5 on {host} for at least 90s (load1={f['load1']})."
    return None,'LOW',''

from sqlalchemy import text
from datetime import datetime,timezone,timedelta

def query_prom(promql: str) -> dict:
    try:
        r = httpx.get(f"{PROM_URL}/api/v1/query", params={"query": promql}, timeout=5.0)
        out = {}
        for item in r.json().get("data", {}).get("result", []):
            m = item.get("metric", {})
            raw_inst = m.get("node") or m.get("instance", "").split(":")[0]
            inst = IP_TO_HOST.get(raw_inst, raw_inst)
            if inst:
                out[inst] = float(item["value"][1])
        return out
    except Exception:
        return {}

def collect_node_features() -> dict:
    node_up = query_prom('up{job="cluster-nodes"}')
    cpu_idle = query_prom('avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[2m]))')
    mem_avail = query_prom('node_memory_MemAvailable_bytes')
    mem_total = query_prom('node_memory_MemTotal_bytes')
    disk_avail = query_prom('node_filesystem_avail_bytes{mountpoint="/"}')
    disk_size = query_prom('node_filesystem_size_bytes{mountpoint="/"}')
    load1 = query_prom('node_load1')
    stamps=query_prom('timestamp(up{job="cluster-nodes"})')
    scheduler={}
    for line in command('sinfo','-Nh','-o','%N|%t').splitlines():
        host,_,state=line.partition('|')
        scheduler[host]=state.lower()
    explicit=query_prom('timestamp(slurm_node_state{detail=~"down|down[*]|idle[*]|alloc[*]|mix[*]|unk[*]"})')
    allocated=query_prom('timestamp(slurm_node_state{detail="alloc"})')
    exporter=query_prom('up{job="slurm-cluster"}')
    slurm_ok=exporter.get('cloud-master')==1

    features = {}
    for host in ["cloud-master", "cloud-worker1", "local-node1", "local-node2"]:
        stamp=stamps.get(host,0)
        if node_up.get(host)!=1 or not 0<=time.time()-stamp<32:continue
        if any(not math.isfinite(metric.get(host,float('nan'))) for metric in (mem_total,mem_avail,disk_size,disk_avail,load1,cpu_idle)):continue
        m_tot,d_tot=mem_total[host],disk_size[host]
        if m_tot<=0 or d_tot<=0:continue
        state=scheduler.get(host,'unknown')
        if state not in ('idle','mix','drain','drng'):
            metric=allocated if state=='alloc' else explicit
            if not slurm_ok or not 0<=time.time()-metric.get(host,0)<32:state='unknown'
        cpu=round((1.0-cpu_idle[host])*100,2)
        s_up=float(host=='cloud-master' or state in ('idle','mix','alloc'))
        features[host] = {
            "node_alive": node_up.get(host, 0.0) == 1.0,
            "cpu_used_pct": round((1.0 - cpu_idle.get(host, 1.0)) * 100.0, 2),
            "mem_used_pct": round((1.0 - (mem_avail.get(host, m_tot) / m_tot)) * 100.0, 2),
            "disk_used_pct": round((1.0 - (disk_avail.get(host, d_tot) / d_tot)) * 100.0, 2),
            "load1": round(load1.get(host, 0.0), 2),
            "slurm_up": s_up,
            "slurm_alloc": float(state=='alloc'),"scheduler":state,"sample":stamp,
            "progress":job_progress(host) if state=='alloc' and 0<=cpu<2 else None,
        }
    return features

def run_anomaly_scan(db: Session) -> list:
    feats = collect_node_features()
    if not db.execute(text("select pg_try_advisory_xact_lock(80372155)")).scalar():
        return []
    nodes = {n.node_name: n for n in db.query(ClusterNode).all()}
    base = np.array([[12.0, 35.0, 42.0, 0.25, 1.0], [18.0, 40.0, 45.0, 0.40, 1.0], [25.0, 48.0, 44.0, 0.60, 1.0]])
    keys = [h for h, f in feats.items() if f["node_alive"]]
    if not keys:
        return []
    mat = np.array([[feats[h]["cpu_used_pct"], feats[h]["mem_used_pct"], feats[h]["disk_used_pct"], feats[h]["load1"], feats[h]["slurm_up"]] for h in keys])
    clf = IsolationForest(contamination=0.15, random_state=42).fit(np.vstack([base, mat]))
    scores = clf.decision_function(mat)
    created = []
    for idx, host in enumerate(keys):
        f, n_obj = feats[host], nodes.get(host)
        if not n_obj:
            continue
        recent=db.query(AnomalyDetection.features_json).filter(
            AnomalyDetection.node_id==n_obj.node_id,
            AnomalyDetection.detected_at>=datetime.now(timezone.utc)-timedelta(minutes=7)
        ).order_by(AnomalyDetection.detected_at.desc()).limit(100).all()
        itype,sev,desc=classify(host,f,[r[0] or {} for r in recent])
        det = AnomalyDetection(node_id=n_obj.node_id, algorithm="IsolationForest+MultiRule", model_version="v2.1", anomaly_score=round(float(scores[idx]), 4), is_anomaly=bool(itype), features_json=f)
        db.add(det); db.flush()
        if itype:
            # A delayed scan must not recreate an incident from pre-recovery evidence.
            closed=db.query(Incident.resolved_at).filter(
                Incident.node_id==n_obj.node_id, Incident.incident_type==itype,
                Incident.source=='ML_ENGINE', Incident.resolved_at.isnot(None)
            ).order_by(Incident.resolved_at.desc()).first()
            if closed:
                cutoff=closed[0].timestamp()
                if f['sample']<=cutoff:continue
                post=[r[0] for r in recent if (r[0] or {}).get('sample',0)>cutoff]
                if classify(host,f,post)[0]!=itype:continue
        if itype and not db.query(Incident).filter(Incident.node_id == n_obj.node_id, Incident.incident_type == itype, Incident.status.in_(["OPEN", "INVESTIGATING", "REMEDIATING"])).first():
            inc = Incident(node_id=n_obj.node_id, incident_type=itype, severity=sev, status="OPEN", source="ML_ENGINE", description=desc)
            db.add(inc); db.flush(); det.incident_id = inc.incident_id
            created.append({"incident_id": inc.incident_id, "node": host, "type": itype, "severity": sev})
    db.commit()
    return created
