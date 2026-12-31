"""Guarded dispatch. Never infer approval arguments from free-form AI text."""
import json
import re
import subprocess
from datetime import datetime, timezone
import httpx
from fastapi import HTTPException
from app.database import settings
from app.models.tables import (Incident, ClusterNode, RcaReport, PlaybookExecution,
                               VerificationResult, AuditLog, ApprovalRequest)

WORKERS = {'local-node1', 'local-node2', 'cloud-worker1'}
ROOT = '/home/acc-hpc/hpc-ansible'


def _verify_node_health(node_name, after):
    if node_name not in WORKERS:
        return False, {'error': 'unknown worker'}
    try:
        now = datetime.now(timezone.utc)
        query = 'slurm_node_state{node="' + node_name + '"}'
        result = {}
        for key, expr in [('state', query), ('timestamp', 'timestamp('+query+')')]:
            r = httpx.get(settings.prometheus_url+'/api/v1/query',
                          params={'query': expr}, timeout=4)
            r.raise_for_status()
            body = r.json()
            if body['status'] != 'success':
                raise ValueError()
            row, = body['data']['result']
            if row['metric']['node'] != node_name or row['metric']['detail'].lower() != 'idle':
                raise ValueError()
            result[key] = float(row['value'][1])
        valid = (result['state'] == 1 and result['timestamp'] > after.timestamp()
                 and 0 <= now.timestamp()-result['timestamp'] <= 45)
        return valid, {'node': node_name, 'verified': valid, 'sample': str(result['timestamp'])}
    except (httpx.HTTPError, KeyError, ValueError, TypeError, IndexError, AttributeError):
        return False, {'node': node_name, 'error': 'Missing or ambiguous idle evidence'}


def execute_remediation(db, incident_id, approval_id=None, admin_id=None):
    if not approval_id:
        return {'status': 'HELD', 'reason': 'Explicit approval required'}
    req = db.query(ApprovalRequest).filter_by(approval_id=approval_id).with_for_update().first()
    inc = db.query(Incident).filter_by(incident_id=incident_id).with_for_update().first()
    now = datetime.now(timezone.utc)
    if (not req or req.incident_id != incident_id or req.approval_status != 'APPROVED'
            or not req.expires_at or req.expires_at <= now or not inc
            or inc.status != 'INVESTIGATING' or inc.resolved_at):
        raise HTTPException(409, 'Stale or mismatched decision')
    node = db.query(ClusterNode).filter_by(node_id=inc.node_id).first()
    rca = db.query(RcaReport).filter_by(incident_id=incident_id).order_by(RcaReport.created_at.desc()).first()
    match = re.fullmatch(r'playbook:(restart_slurmd|drain_and_burst_cloud)\.yml \(risk=HIGH\)',
                         (rca.recommended_action or '') if rca else '')
    if not node or node.node_name not in WORKERS or not match:
        raise HTTPException(409, 'Needs operator review or explicit job/file parameters')
    play = match[1]+'.yml'
    target = node.node_name
    action = 'restart' if match[1]=='restart_slurmd' else 'drain'
    if (req.requested_action != f'Execute {play} on {target}'
            or (action=='drain' and target=='cloud-worker1')
            or db.query(PlaybookExecution).filter_by(incident_id=incident_id).first()):
        raise HTTPException(409, 'Target conflict or previous attempt')
    # Require an authenticated administrator binding supplied by the caller.
    if not admin_id or req.admin_id != admin_id:
        raise HTTPException(403, 'Authenticated operator required')
    exe = PlaybookExecution(incident_id=incident_id, approval_id=approval_id,
                            target_node_id=node.node_id, playbook_name=play,
                            execution_status='RUNNING', started_at=now)
    inc.status = 'REMEDIATING'
    db.add(exe)
    db.flush()
    eid = exe.execution_id
    db.commit()
    args = dict(target_node=target, apply_change=True, confirm_target=action+':'+target)
    try:
        proc = subprocess.run(['ansible-playbook','-i',ROOT+'/inventory.ini',
                               ROOT+'/guarded/'+play,'-e',json.dumps(args)],
                              cwd=ROOT, capture_output=True, text=True, timeout=120)
        marker = 'restarted' if action=='restart' else 'drained'
        changed = proc.returncode == 0 and re.search(
            r'"'+marker+r'"\s*:\s*true\b',proc.stdout) is not None
        exe.output = json.dumps({marker: changed, 'target': target, 'execution_id': eid})
        exe.execution_status = 'SUCCESS' if changed else 'FAILED'
    except (OSError, subprocess.TimeoutExpired):
        exe.error_message = 'Outcome uncertain. Inspect before retry.'
        exe.execution_status = 'FAILED'
    exe.completed_at = datetime.now(timezone.utc)
    if exe.execution_status == 'FAILED':
        inc.status = 'INVESTIGATING'
    # Completion alone cannot close an incident. Require separate fresh observations.
    db.add(AuditLog(admin_id=admin_id, incident_id=incident_id, actor_type='ADMIN',
                    action='REMEDIATION_ATTEMPT', details={'execution_id': eid,
                    'result': exe.execution_status, 'target': target}))
    db.commit()
    return {'execution_id': eid, 'execution_status': exe.execution_status,
            'verification_status': ('PENDING' if exe.execution_status=='SUCCESS' and action=='restart' else 'MANUAL_REVIEW')}


def process_auto_remediations(db):
    return [{'incident_id': i.incident_id, 'status': 'HELD',
             'reason': 'Requires independent operator verification'}
            for i in db.query(Incident).filter_by(status='REMEDIATING').all()]
