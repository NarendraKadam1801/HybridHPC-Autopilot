from datetime import datetime, timezone
from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session
import httpx

from app.database import get_db, settings
from app.models.tables import ClusterNode, SlurmJob, JobNode, Incident, AnomalyDetection, RcaReport, ApprovalRequest, PlaybookExecution, AuditLog
from app.services.anomaly_worker import run_anomaly_scan
from app.services.rca_agent import process_open_incidents
from app.services.remediation_engine import execute_remediation, process_auto_remediations

app = FastAPI(title="Hybrid HPC AIOps Control Plane API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

CLUSTER_INVENTORY = [
    {"node_name": "cloud-master",  "node_type": "HEAD",    "environment": "AWS",   "ip_address": "100.111.65.96",  "location": "AWS Sydney (ap-southeast-2)", "cpu_cores": 2, "total_ram_gb": 2.00},
    {"node_name": "cloud-worker1", "node_type": "CLOUD",   "environment": "AWS",   "ip_address": "100.127.26.102", "location": "AWS Sydney (ap-southeast-2)", "cpu_cores": 2, "total_ram_gb": 2.00},
    {"node_name": "local-node1",   "node_type": "COMPUTE", "environment": "LOCAL", "ip_address": "100.101.126.75", "location": "Pune On-Prem (MacBook M2)",   "cpu_cores": 2, "total_ram_gb": 2.00},
    {"node_name": "local-node2",   "node_type": "COMPUTE", "environment": "LOCAL", "ip_address": "100.79.249.75",  "location": "Pune On-Prem (MacBook M2)",   "cpu_cores": 2, "total_ram_gb": 2.00},
]

class DecisionPayload(BaseModel):
    comment: str | None = None

@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    db_ok = db.execute(text("SELECT 1")).scalar() == 1
    prom_ok = False
    try:
        prom_ok = httpx.get(f"{settings.prometheus_url}/-/healthy", timeout=2.0).status_code == 200
    except Exception:
        pass
    return {"status": "healthy" if db_ok else "degraded", "postgres": db_ok, "prometheus": prom_ok}

@app.post("/api/v1/sync/nodes")
def sync_cluster_nodes(db: Session = Depends(get_db)):
    live_states = {}
    try:
        r = httpx.get(f"{settings.prometheus_url}/api/v1/query", params={"query": "slurm_node_state"}, timeout=3.0)
        for item in r.json().get("data", {}).get("result", []):
            m = item["metric"]
            live_states[m["node"]] = m.get("detail", m.get("state", "UNKNOWN")).upper()
    except Exception:
        pass
    for spec in CLUSTER_INVENTORY:
        node = db.query(ClusterNode).filter_by(node_name=spec["node_name"]).first()
        health = "HEALTHY" if spec["node_name"] == "cloud-master" else live_states.get(spec["node_name"], "UNKNOWN")
        if not node:
            db.add(ClusterNode(**spec, health_status=health, last_seen_at=datetime.now(timezone.utc)))
        else:
            node.health_status = health
            node.last_seen_at = datetime.now(timezone.utc)
    db.commit()
    return {"synced_nodes": len(CLUSTER_INVENTORY)}

@app.post("/api/v1/sync/jobs")
def sync_slurm_jobs(db: Session = Depends(get_db)):
    synced = 0
    try:
        with open(settings.slurm_jobcomp_path, "r") as f:
            for line in f:
                fields = dict(tok.split("=", 1) for tok in line.strip().split() if "=" in tok)
                if "JobId" not in fields:
                    continue
                jid = int(fields["JobId"])
                if not db.query(SlurmJob).filter_by(job_id=jid).first():
                    exit_raw = fields.get("ExitCode", "0:0").split(":")[0]
                    db.add(SlurmJob(job_id=jid, job_name=fields.get("Name"), user_name=fields.get("UserId", "").split("(")[0], partition_name=fields.get("Partition"), job_state=fields.get("JobState"), exit_code=int(exit_raw) if exit_raw.isdigit() else 0))
                    db.flush()
                    node = db.query(ClusterNode).filter_by(node_name=fields.get("NodeList")).first()
                    if node:
                        db.add(JobNode(job_id=jid, node_id=node.node_id))
                    synced += 1
        db.commit()
    except FileNotFoundError:
        return {"error": "jobcomp.txt not found", "synced_jobs": 0}
    return {"synced_jobs": synced}

@app.get("/api/v1/nodes")
def list_nodes(db: Session = Depends(get_db)):
    return db.query(ClusterNode).order_by(ClusterNode.node_id).all()

@app.get("/api/v1/jobs")
def list_jobs(db: Session = Depends(get_db)):
    return db.query(SlurmJob).order_by(SlurmJob.job_id.desc()).limit(50).all()

@app.get("/api/v1/incidents")
def list_incidents(db: Session = Depends(get_db)):
    return db.query(Incident).order_by(Incident.detected_at.desc()).limit(50).all()

@app.post("/api/v1/ai/run-cycle")
def trigger_ai_cycle(db: Session = Depends(get_db)):
    anomalies = run_anomaly_scan(db)
    rcas = process_open_incidents(db)
    auto_fixes = process_auto_remediations(db)
    return {"new_incidents": anomalies, "diagnosed_rcas": rcas, "auto_remediations": auto_fixes}

@app.get("/api/v1/anomalies")
def list_anomalies(db: Session = Depends(get_db)):
    return db.query(AnomalyDetection).order_by(AnomalyDetection.detected_at.desc()).limit(30).all()

@app.get("/api/v1/rca-reports")
def list_rcas(db: Session = Depends(get_db)):
    return db.query(RcaReport).order_by(RcaReport.created_at.desc()).limit(30).all()

@app.get("/api/v1/approvals")
def list_approvals(db: Session = Depends(get_db)):
    return db.query(ApprovalRequest).order_by(ApprovalRequest.requested_at.desc()).limit(30).all()

@app.post("/api/v1/approvals/{approval_id}/approve")
def approve_remediation(approval_id: int, body: DecisionPayload = DecisionPayload(), db: Session = Depends(get_db)):
    req = db.query(ApprovalRequest).filter_by(approval_id=approval_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Approval request not found")
    if req.approval_status != "PENDING":
        raise HTTPException(status_code=400, detail=f"Request already {req.approval_status}")
    req.approval_status = "APPROVED"
    req.decided_at = datetime.now(timezone.utc)
    if body.comment:
        req.comment = body.comment
    db.flush()
    result = execute_remediation(db, incident_id=req.incident_id, approval_id=req.approval_id)
    return {"approval_id": approval_id, "status": "APPROVED", "execution": result}

@app.post("/api/v1/approvals/{approval_id}/reject")
def reject_remediation(approval_id: int, body: DecisionPayload = DecisionPayload(), db: Session = Depends(get_db)):
    req = db.query(ApprovalRequest).filter_by(approval_id=approval_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Approval request not found")
    req.approval_status = "REJECTED"
    req.decided_at = datetime.now(timezone.utc)
    if body.comment:
        req.comment = body.comment
    inc = db.query(Incident).filter_by(incident_id=req.incident_id).first()
    if inc:
        inc.status = "FAILED"
    db.add(AuditLog(incident_id=req.incident_id, actor_type="ADMIN", action="APPROVAL_REJECTED", details={"approval_id": approval_id}))
    db.commit()
    return {"approval_id": approval_id, "status": "REJECTED"}

@app.get("/api/v1/executions")
def list_executions(db: Session = Depends(get_db)):
    return db.query(PlaybookExecution).order_by(PlaybookExecution.execution_id.desc()).limit(30).all()

@app.get("/api/v1/audit-logs")
def list_audit_logs(db: Session = Depends(get_db)):
    return db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(50).all()
