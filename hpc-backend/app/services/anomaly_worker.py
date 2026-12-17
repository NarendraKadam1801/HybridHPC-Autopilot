import os, httpx
import numpy as np
from sklearn.ensemble import IsolationForest
from sqlalchemy.orm import Session
from app.models.tables import ClusterNode, Incident, AnomalyDetection

PROM_URL = os.getenv("PROMETHEUS_URL", "http://127.0.0.1:9090")

def query_prom(promql: str) -> dict:
    try:
        r = httpx.get(f"{PROM_URL}/api/v1/query", params={"query": promql}, timeout=5.0)
        out = {}
        for item in r.json().get("data", {}).get("result", []):
            m = item.get("metric", {})
            inst = m.get("node") or m.get("instance", "").split(":")[0]
            if inst:
                out[inst] = float(item["value"][1])
        return out
    except Exception:
        return {}

def collect_node_features() -> dict:
    node_up = query_prom('up{job="node_exporter"}')
    cpu_idle = query_prom('avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[2m]))')
    mem_avail = query_prom('node_memory_MemAvailable_bytes')
    mem_total = query_prom('node_memory_MemTotal_bytes')
    disk_avail = query_prom('node_filesystem_avail_bytes{mountpoint="/"}')
    disk_size = query_prom('node_filesystem_size_bytes{mountpoint="/"}')
    load1 = query_prom('node_load1')
    slurm_idle = query_prom('slurm_node_state{state="idle"}')
    slurm_alloc = query_prom('slurm_node_state{state="allocated"}')

    features = {}
    for host in ["cloud-master", "cloud-worker1", "local-node1", "local-node2"]:
        m_tot = mem_total.get(host, 1.0) or 1.0
        d_tot = disk_size.get(host, 1.0) or 1.0
        s_up = 1.0 if host == "cloud-master" else (1.0 if (slurm_idle.get(host, 0.0) + slurm_alloc.get(host, 0.0)) > 0 else 0.0)
        features[host] = {
            "node_alive": node_up.get(host, 0.0) == 1.0,
            "cpu_used_pct": round((1.0 - cpu_idle.get(host, 1.0)) * 100.0, 2),
            "mem_used_pct": round((1.0 - (mem_avail.get(host, m_tot) / m_tot)) * 100.0, 2),
            "disk_used_pct": round((1.0 - (disk_avail.get(host, d_tot) / d_tot)) * 100.0, 2),
            "load1": round(load1.get(host, 0.0), 2),
            "slurm_up": s_up,
            "slurm_alloc": slurm_alloc.get(host, 0.0),
        }
    return features

def run_anomaly_scan(db: Session) -> list:
    feats = collect_node_features()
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
        itype, sev, desc = None, "LOW", ""
        if host != "cloud-master" and f["slurm_up"] == 0.0:
            itype, sev, desc = "SLURM_NODE_UNAVAILABLE", "LOW", f"Node {host} is reachable over Tailscale but stuck in Slurm DRAIN/DOWN."
        elif f["disk_used_pct"] > 85.0:
            itype, sev, desc = "DISK_SPACE_CRITICAL", "LOW", f"Root disk usage on {host} is {f['disk_used_pct']}% (>85%)."
        elif f["slurm_alloc"] > 0 and f["cpu_used_pct"] < 2.0:
            itype, sev, desc = "ZOMBIE_HUNG_JOB", "LOW", f"Allocated workload on {host} using {f['cpu_used_pct']}% CPU."
        elif f["mem_used_pct"] > 90.0:
            itype, sev, desc = "MEMORY_PRESSURE_OOM_RISK", "HIGH", f"Memory usage on {host} is {f['mem_used_pct']}% (>90%)."
        elif f["load1"] > 5.0 or scores[idx] < -0.15:
            itype, sev, desc = "COMPUTE_OVERLOAD_ANOMALY", "HIGH", f"Overload anomaly on {host} (load1={f['load1']})."
        det = AnomalyDetection(node_id=n_obj.node_id, algorithm="IsolationForest+MultiRule", model_version="v2.0", anomaly_score=round(float(scores[idx]), 4), is_anomaly=bool(itype), features_json=f)
        db.add(det); db.flush()
        if itype and not db.query(Incident).filter(Incident.node_id == n_obj.node_id, Incident.incident_type == itype, Incident.status.in_(["OPEN", "INVESTIGATING", "REMEDIATING"])).first():
            inc = Incident(node_id=n_obj.node_id, incident_type=itype, severity=sev, status="OPEN", source="ML_ENGINE", description=desc)
            db.add(inc); db.flush(); det.incident_id = inc.incident_id
            created.append({"incident_id": inc.incident_id, "node": host, "type": itype, "severity": sev})
    db.commit()
    return created
