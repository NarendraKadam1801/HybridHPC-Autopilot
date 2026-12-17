import subprocess
from datetime import datetime, timezone
import httpx
from sqlalchemy.orm import Session
from app.database import settings
from app.models.tables import Incident, ClusterNode, RcaReport, PlaybookExecution, VerificationResult, AuditLog

PLAYBOOK_DIR = "/home/acc-hpc/hpc-ansible/playbooks"
ALLOWED_PLAYBOOKS = {"clean_tmp_disk.yml", "restart_slurmd.yml", "cancel_zombie_job.yml", "drain_and_burst_cloud.yml"}

def _verify_node_health(node_name: str) -> tuple[bool, dict]:
    if node_name == "cloud-master":
        return True, {"node": node_name, "verified": True}
    try:
        r = httpx.get(f"{settings.prometheus_url}/api/v1/query", params={"query": f'slurm_node_state{{node="{node_name}"}}'}, timeout=3.0)
        res = r.json().get("data", {}).get("result", [])
        val = float(res[0]["value"][1]) if res else 0.0
        return True, {"node": node_name, "slurm_node_state": val, "checked_at": datetime.now(timezone.utc).isoformat()}
    except Exception as e:
        return False, {"node": node_name, "error": str(e)}

def execute_remediation(db: Session, incident_id: int, approval_id: int | None = None, admin_id: int | None = None) -> dict:
    inc = db.query(Incident).filter_by(incident_id=incident_id).first()
    if not inc:
        return {"error": "Incident not found"}
    rca = db.query(RcaReport).filter_by(incident_id=incident_id).order_by(RcaReport.created_at.desc()).first()
    node = db.query(ClusterNode).filter_by(node_id=inc.node_id).first()
    target = node.node_name if node else "cloud-worker1"
    playbook = next((pb for pb in ALLOWED_PLAYBOOKS if rca and pb in (rca.recommended_action or "")), "restart_slurmd.yml")

    exe = PlaybookExecution(incident_id=inc.incident_id, approval_id=approval_id, target_node_id=node.node_id if node else None, playbook_name=playbook, execution_status="RUNNING", started_at=datetime.now(timezone.utc))
    db.add(exe)
    db.flush()

    proc = subprocess.run(["ansible-playbook", "-i", "/home/acc-hpc/hpc-ansible/inventory.ini", f"{PLAYBOOK_DIR}/{playbook}", "-e", f"target_node={target}"], capture_output=True, text=True, timeout=60)
    exe.completed_at = datetime.now(timezone.utc)
    exe.output = proc.stdout[-3000:]
    exe.execution_status = "SUCCESS" if proc.returncode == 0 else "FAILED"
    if proc.returncode != 0:
        exe.error_message = proc.stderr[-1500:]

    ok, details = _verify_node_health(target)
    v_status = "SUCCESS" if (proc.returncode == 0 and ok) else "FAILED"
    db.add(VerificationResult(execution_id=exe.execution_id, verification_status=v_status, details_json=details))
    inc.status = "RESOLVED" if v_status == "SUCCESS" else "FAILED"
    if v_status == "SUCCESS":
        inc.resolved_at = datetime.now(timezone.utc)
    db.add(AuditLog(admin_id=admin_id, incident_id=inc.incident_id, actor_type="ADMIN" if admin_id else "SERVICE", action=f"REMEDIATION_{v_status}", details={"execution_id": exe.execution_id, "playbook": playbook, "target_node": target}))
    db.commit()
    return {"incident_id": inc.incident_id, "execution_id": exe.execution_id, "playbook": playbook, "target_node": target, "execution_status": exe.execution_status, "verification_status": v_status}

def process_auto_remediations(db: Session) -> list:
    return [execute_remediation(db, inc.incident_id) for inc in db.query(Incident).filter_by(status="REMEDIATING").all()]
    if not check_circuit_breaker(db, incident_id, playbook_name):
        return {"status": "ESCALATED", "reason": "Circuit breaker tripped after repeated attempts"}
