"""Expire unusable requests and verify natural recovery without executing repairs."""
import math,re
from datetime import datetime,timezone
from sqlalchemy import text
from app.models.tables import Incident,ClusterNode,ApprovalRequest,PlaybookExecution,AuditLog
from app.services.anomaly_worker import query_prom,IP_TO_HOST
from app.services.verifier import slurm

RULES={
    'COMPUTE_OVERLOAD_ANOMALY':'node_load1{job="cluster-nodes"} >= 0 and node_load1{job="cluster-nodes"} < 4',
    'DISK_SPACE_CRITICAL':'(node_filesystem_avail_bytes{job="cluster-nodes",mountpoint="/"} / node_filesystem_size_bytes{job="cluster-nodes",mountpoint="/"}) > 0.20',
    'MEMORY_PRESSURE_OOM_RISK':'(node_memory_MemAvailable_bytes{job="cluster-nodes"} / node_memory_MemTotal_bytes{job="cluster-nodes"}) > 0.15',
    'SLURM_NODE_UNAVAILABLE':'slurm_node_state{job="slurm-cluster",detail="idle"}'
}
def observe(name,kind):
    if name not in IP_TO_HOST.values() or kind not in RULES:return None
    stamps=[query_prom('timestamp(up{job="cluster-nodes"} == 1)').get(name)]
    if kind=='SLURM_NODE_UNAVAILABLE':
        if slurm(name)!='IDLE':return None
        stamps.append(query_prom('timestamp(up{job="slurm-cluster"} == 1)').get('cloud-master'))
    # Timestamp raw series rather than a computed vector with the evaluation time.
    for series in set(re.findall(r'\w+\{[^}]+\}',RULES[kind])):
        stamps.append(query_prom('timestamp('+series+')').get(name))
    value=query_prom(RULES[kind]).get(name)
    if kind=="SLURM_NODE_UNAVAILABLE" and value!=1:return None
    if value is None or not all(stamps):return None
    if not math.isfinite(value) or not all(math.isfinite(t) for t in stamps):return None
    return dict(node=name,kind=kind,first=min(stamps),last=max(stamps),value=value)

def confirmed(old,sample,after,now):
    def valid(x):
        return x and after<x['first']<=x['last']<=now and x['last']-x['first']<32
    return bool(valid(old) and valid(sample) and old['node']==sample['node']
                and old['kind']==sample['kind'] and now-sample['first']<32
                and 30<=sample['first']-old['first']<=90 and sample['first']>old['last'])

def reconcile(db,previous,clock=lambda:datetime.now(timezone.utc)):
    current={}
    candidates=db.query(Incident.incident_id,Incident.incident_type,ClusterNode.node_name).join(
        ClusterNode,ClusterNode.node_id==Incident.node_id).filter(
        Incident.source=='ML_ENGINE',Incident.status=='INVESTIGATING',
        Incident.incident_type.in_(list(RULES)),Incident.resolved_at.is_(None)).all()
    readings={}
    for iid,kind,name in candidates:
        try:readings[iid]=observe(name,kind)
        except Exception:readings[iid]=None
    if not db.execute(text('select pg_try_advisory_xact_lock(80372155)')).scalar():
        db.rollback()
        return {}
    now=clock()
    def expire(req,reason):
        req.approval_status='EXPIRED'
        db.add(AuditLog(incident_id=req.incident_id,actor_type='SERVICE',
                        action='APPROVAL_EXPIRED',details=dict(approval_id=req.approval_id,reason=reason)))
    # Same lock order as the operator decision endpoint. Never skip a locked decision.
    pending=db.query(ApprovalRequest).filter(ApprovalRequest.approval_status=='PENDING',ApprovalRequest.incident_id.in_(db.query(Incident.incident_id).filter_by(source='ML_ENGINE'))).order_by(
        ApprovalRequest.approval_id).with_for_update(nowait=True).all()
    for req in pending:
        inc=db.query(Incident).filter_by(incident_id=req.incident_id).with_for_update(nowait=True).one()
        if inc.source!='ML_ENGINE':continue
        if inc.status=='RESOLVED':expire(req,'incident already resolved')
        elif not req.expires_at or req.expires_at<=now:expire(req,'deadline passed or missing')
    db.flush()
    for iid,sample in readings.items():
        if not sample:continue
        inc=db.query(Incident).filter_by(incident_id=iid,status='INVESTIGATING',
              source='ML_ENGINE',resolved_at=None).with_for_update(nowait=True).first()
        if not inc or inc.incident_type!=sample['kind']:continue
        node=db.query(ClusterNode).filter_by(node_id=inc.node_id,node_name=sample['node']).first()
        if not node or db.query(PlaybookExecution).filter_by(incident_id=iid).first():continue
        if db.query(PlaybookExecution).filter(PlaybookExecution.target_node_id==inc.node_id,
                PlaybookExecution.execution_status.in_(['RUNNING','PENDING'])).first():continue
        requests=db.query(ApprovalRequest).filter_by(incident_id=iid).all()
        if any(r.approval_status not in ('EXPIRED','REJECTED','PENDING') for r in requests):continue
        after=max(inc.updated_at,inc.detected_at).timestamp()
        if not (after<sample['first']<=sample['last']<=now.timestamp()<sample['first']+32):continue
        old=previous.get(iid)
        if not confirmed(old,sample,after,now.timestamp()):
            current[iid]=old if old and old['first']<=sample['first']<old['first']+30 else sample
            continue
        for req in requests:
            if req.approval_status=='PENDING':expire(req,'verified recovery before dispatch')
        inc.status='RESOLVED'
        inc.resolved_at=now
        db.add(AuditLog(incident_id=iid,actor_type='SERVICE',action='RECOVERED_WITHOUT_EXECUTION',
                        details=dict(samples=[old,sample],rule=RULES[inc.incident_type],repair_credited=False)))
    db.commit()
    return current
