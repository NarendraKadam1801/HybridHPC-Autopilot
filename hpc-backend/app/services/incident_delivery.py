"""One Alertmanager fingerprint per ML incident. Audit acceptance separately from delivery."""
from datetime import datetime,timezone,timedelta
import httpx
from sqlalchemy import text
from app.models.tables import Incident,ClusterNode,AuditLog
from app.services.delivery import submit

START='INCIDENT_ALERT_ACCEPTED'
END='INCIDENT_END_ACCEPTED'
VERIFIED=('RECOVERY_VERIFIED','RECOVERED_WITHOUT_EXECUTION')

def plan(inc,name,events,now):
    starts=[a for a in events if a.action==START]
    closed=inc.status=='RESOLVED' and inc.resolved_at is not None
    if any(a.action==END for a in events):return
    if closed:
        if not starts:return
        verified=any(a.action in VERIFIED for a in events)
        msg='Recovery verified' if verified else 'Record closed · check audit for outcome'
        end=inc.resolved_at
    else:
        if inc.resolved_at or inc.status not in ('OPEN','INVESTIGATING','REMEDIATING'):return
        if starts and now-max(a.created_at for a in starts)<timedelta(hours=1):return
        msg='Incident active · review dashboard'
        end=now+timedelta(hours=24)
    label=str(inc.incident_id)
    body=dict(labels=dict(alertname='HpcIncident',incident=label,node=name,instance='INC-'+label,
                          severity=inc.severity.lower()),
              annotations=dict(summary=f'INC-{label} · {name} · {inc.incident_type} · {msg}'),
              startsAt=inc.detected_at.isoformat(),endsAt=end.isoformat())
    return (END if closed else START),body

def dispatch(db):
    if not db.execute(text('select pg_try_advisory_xact_lock(80372156)')).scalar():
        db.rollback()
        return
    sent=db.query(AuditLog.incident_id).filter(AuditLog.action==START,AuditLog.incident_id.isnot(None))
    done=db.query(AuditLog.incident_id).filter(AuditLog.action==END,AuditLog.incident_id.isnot(None))
    rows=db.query(Incident,ClusterNode.node_name).join(ClusterNode,ClusterNode.node_id==Incident.node_id).filter(
        Incident.source=='ML_ENGINE',~Incident.incident_id.in_(done),
        (Incident.status!='RESOLVED')|Incident.incident_id.in_(sent)).order_by(Incident.incident_id).all()
    with httpx.Client(trust_env=False) as client:
        for inc,name in rows:
            events=db.query(AuditLog).filter_by(incident_id=inc.incident_id).all()
            task=plan(inc,name,events,datetime.now(timezone.utc))
            if not task:continue
            action,body=task
            try:submit(client,body)
            except httpx.HTTPError:
                print('Alertmanager handoff failed',inc.incident_id,flush=True)
                continue
            db.add(AuditLog(incident_id=inc.incident_id,actor_type='SERVICE',action=action,
                            details={'destination':'Alertmanager','summary':body['annotations']['summary']}))
    db.commit()
