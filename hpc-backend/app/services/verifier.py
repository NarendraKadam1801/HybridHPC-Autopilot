"""Poll approved restarts only. Keep evidence in memory until verified."""
import json
import subprocess
from dataclasses import asdict
from datetime import datetime, timezone, timedelta
from app.models.tables import (ApprovalRequest, PlaybookExecution, Incident,
                              ClusterNode, VerificationResult, AuditLog)
from app.services.recovery import Sample, verify


def slurm(name):
    if name not in ('cloud-worker1','local-node1','local-node2'):
        return None
    row = subprocess.check_output(['sinfo','-N','-h','-n',name,'-o','%N|%T'],
                                  text=True, timeout=8).strip()
    return 'IDLE' if row.lower() == name+'|idle' else None


def poll(db, previous, clock=lambda: datetime.now(timezone.utc)):
    current = {}
    rows = (db.query(Incident, PlaybookExecution, ClusterNode, ApprovalRequest)
            .join(PlaybookExecution, PlaybookExecution.incident_id==Incident.incident_id)
            .join(ClusterNode, ClusterNode.node_id==Incident.node_id)
            .join(ApprovalRequest, ApprovalRequest.approval_id==PlaybookExecution.approval_id)
            .filter(Incident.status=='REMEDIATING', Incident.resolved_at.is_(None),
                    Incident.incident_type=='SLURM_NODE_UNAVAILABLE',
                    PlaybookExecution.playbook_name=='restart_slurmd.yml',
                    PlaybookExecution.execution_status=='SUCCESS')
            .with_for_update(skip_locked=True).all())
    for inc, exe, node, req in rows:
        iid, eid, name = inc.incident_id, exe.execution_id, node.node_name
        if (req.incident_id != iid or not req.admin_id or req.approval_status!='APPROVED'
                or req.requested_action!='Execute restart_slurmd.yml on '+name
                or exe.target_node_id != node.node_id or not exe.completed_at
                or not req.expires_at or not req.decided_at or not exe.started_at
                or not req.decided_at <= exe.started_at < req.expires_at
                or exe.started_at > exe.completed_at or not inc.updated_at):
            continue
        try:
            receipt = json.loads(exe.output)
        except (ValueError,TypeError):
            continue
        if receipt != dict(restarted=True,target=name,execution_id=eid):
            continue
        if (db.query(PlaybookExecution).filter_by(incident_id=iid).count()!=1
                or db.query(PlaybookExecution).filter(PlaybookExecution.target_node_id==node.node_id,
                   PlaybookExecution.execution_status.in_(['RUNNING','PENDING'])).first()
                or db.query(ApprovalRequest).filter_by(incident_id=iid,approval_status='PENDING').first()
                or db.query(VerificationResult).filter_by(execution_id=eid).first()):
            continue
        if node.health_status!='IDLE' or not node.last_seen_at or slurm(name)!='IDLE':
            continue
        now=clock()
        if not max(inc.updated_at,exe.completed_at)<node.last_seen_at<=now:
            continue
        age=now-node.last_seen_at
        if age>timedelta(seconds=165):
            continue
        old=previous.get(eid)
        if old and old.synced==node.last_seen_at:
            current[eid]=old
            continue
        if age>timedelta(seconds=45):
            continue
        sample=Sample(node.node_id,name,node.last_seen_at,now,'IDLE','IDLE')
        current[eid]=sample
        if not old:
            continue
        evidence=dict(queue_clear=True,approvals_clear=True,outcome='SUCCESS',
                      completed=exe.completed_at,samples=[old,sample])
        if verify(evidence,node.node_id,name,inc.updated_at,now,inc.status):
            continue
        details={'execution_id':eid,'samples':[json.loads(json.dumps(asdict(s),default=str))
                                              for s in (old,sample)]}
        db.add(VerificationResult(execution_id=eid,verification_status='SUCCESS',details_json=details))
        db.add(AuditLog(incident_id=iid,actor_type='SERVICE',action='RECOVERY_VERIFIED',details=details))
        inc.status='RESOLVED'
        inc.resolved_at=now
        current.pop(eid)
    db.commit()
    return current
