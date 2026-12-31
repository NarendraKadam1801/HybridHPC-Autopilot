from datetime import datetime, timezone
from fastapi import Request, FastAPI, Depends, HTTPException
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

from app.services.session_auth import authenticate, ORIGINS, install

app = FastAPI(title="Hybrid HPC AIOps Control Plane API", version="1.0.0")
install(app)
from app.services.lab_api import install_lab
install_lab(app)
app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_methods=["*"], allow_headers=["*"])

CLUSTER_INVENTORY = [
    {"node_name": "cloud-master",  "node_type": "HEAD",    "environment": "AWS",   "ip_address": "192.0.2.10",  "location": "AWS Sydney (ap-southeast-2)", "cpu_cores": 2, "total_ram_gb": 2.00},
    {"node_name": "cloud-worker1", "node_type": "CLOUD",   "environment": "AWS",   "ip_address": "192.0.2.11", "location": "AWS Sydney (ap-southeast-2)", "cpu_cores": 2, "total_ram_gb": 2.00},
    {"node_name": "local-node1",   "node_type": "COMPUTE", "environment": "LOCAL", "ip_address": "192.0.2.12", "location": "Pune On-Prem (MacBook M2)",   "cpu_cores": 2, "total_ram_gb": 2.00},
    {"node_name": "local-node2",   "node_type": "COMPUTE", "environment": "LOCAL", "ip_address": "192.0.2.13",  "location": "Pune On-Prem (MacBook M2)",   "cpu_cores": 2, "total_ram_gb": 2.00},
]

from app.services import telemetry
telemetry.install(app,CLUSTER_INVENTORY)

class DecisionPayload(BaseModel):
    comment: str | None = None

@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    try: db_ok = db.execute(text("SELECT 1")).scalar() == 1
    except Exception: db_ok = False
    prom_ok = False
    try:
        prom_ok = httpx.get(f"{settings.prometheus_url}/-/healthy", timeout=2.0).status_code == 200
    except Exception:
        pass
    return {"status": "healthy" if db_ok and prom_ok else "degraded", "postgres": db_ok, "prometheus": prom_ok}

@app.post("/api/v1/sync/nodes")
def sync_cluster_nodes(db: Session = Depends(get_db)):
    health=telemetry.snapshot(CLUSTER_INVENTORY)['health']
    for spec in CLUSTER_INVENTORY:
        name=spec['node_name']
        node=db.query(ClusterNode).filter_by(node_name=name).with_for_update().first()
        if not node:
            node=ClusterNode(**spec)
            db.add(node)
        result=health[name]
        node.health_status=result['status']
        if result['seen'] is not None:
            observed=datetime.fromtimestamp(result['seen'],timezone.utc)
            if not node.last_seen_at or observed>node.last_seen_at or node.last_seen_at>datetime.now(timezone.utc):
                node.last_seen_at=observed
    db.commit()
    return {'synced_nodes':len(health),'verified':sum(v['seen'] is not None for v in health.values()),'health':health}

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
    states=telemetry.snapshot(CLUSTER_INVENTORY)['health']
    return [dict(vars(n),health_status=states.get(n.node_name,{}).get('status','UNKNOWN'))
            for n in db.query(ClusterNode).order_by(ClusterNode.node_id).all()]

@app.get("/api/v1/jobs")
def list_jobs(db: Session = Depends(get_db)):
    return db.query(SlurmJob).order_by(SlurmJob.job_id.desc()).limit(50).all()

@app.get("/api/v1/incidents")
def list_incidents(db: Session = Depends(get_db)):
    return db.query(Incident).order_by(Incident.detected_at.desc()).limit(50).all()

@app.post("/api/v1/ai/run-cycle")
def trigger_ai_cycle(request: Request, db: Session = Depends(get_db)):
    authenticate(request, db, "scan")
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

def pending_request(db, approval_id):
    req = db.query(ApprovalRequest).filter_by(approval_id=approval_id).with_for_update().first()
    if not req:
        raise HTTPException(status_code=404, detail="Approval request not found")
    if req.approval_status != "PENDING":
        raise HTTPException(status_code=409, detail="Decision already recorded")
    now = datetime.now(timezone.utc)
    if not req.expires_at or req.expires_at <= now:
        req.approval_status = "EXPIRED"
        db.add(AuditLog(incident_id=req.incident_id, actor_type="SERVICE", action="APPROVAL_EXPIRED",
                        details={"approval_id": approval_id}))
        db.commit()
        raise HTTPException(status_code=410, detail="Approval expired")
    inc = db.query(Incident).filter_by(incident_id=req.incident_id).with_for_update().first()
    if not inc or inc.status != "INVESTIGATING" or inc.resolved_at:
        raise HTTPException(status_code=409, detail="Incident is no longer awaiting review")
    return req


@app.post("/api/v1/approvals/{approval_id}/approve")
def approve_remediation(approval_id: int, request: Request, body: DecisionPayload = DecisionPayload(), db: Session = Depends(get_db)):
    admin_id = authenticate(request, db, f"approve:{approval_id}")
    req = pending_request(db, approval_id)
    req.admin_id = admin_id
    db.add(AuditLog(admin_id=admin_id, incident_id=req.incident_id, actor_type="ADMIN",
                    action="APPROVAL_GRANTED", details={"approval_id":approval_id}))
    req.approval_status = "APPROVED"
    req.decided_at = datetime.now(timezone.utc)
    if body.comment:
        req.comment = body.comment
    db.flush()
    if db.query(Incident).filter_by(incident_id=req.incident_id, source="TERMINAL_DRILL").first():
        db.commit()
        return {"approval_id":approval_id,"status":"APPROVED","execution":{"execution_status":"Queued for terminal drill"}}
    result = execute_remediation(db, incident_id=req.incident_id, approval_id=req.approval_id, admin_id=admin_id)
    return {"approval_id": approval_id, "status": "APPROVED", "execution": result}

@app.post("/api/v1/approvals/{approval_id}/reject")
def reject_remediation(approval_id: int, request: Request, body: DecisionPayload = DecisionPayload(), db: Session = Depends(get_db)):
    admin_id = authenticate(request, db, f"reject:{approval_id}")
    req = pending_request(db, approval_id)
    req.admin_id = admin_id
    req.approval_status = "REJECTED"
    req.decided_at = datetime.now(timezone.utc)
    if body.comment:
        req.comment = body.comment
    db.add(AuditLog(admin_id=admin_id, incident_id=req.incident_id, actor_type="ADMIN",
                    action="APPROVAL_REJECTED", details={"approval_id":approval_id}))
    db.commit()
    return {"approval_id":approval_id,"status":"REJECTED"}

@app.get("/api/v1/executions")
def list_executions(db: Session = Depends(get_db)):
    return db.query(PlaybookExecution).order_by(PlaybookExecution.execution_id.desc()).limit(30).all()

@app.get("/api/v1/audit-logs")
def list_audit_logs(db: Session = Depends(get_db)):
    return db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(50).all()

from app.services.live_feed import install_feed
install_feed(app)
