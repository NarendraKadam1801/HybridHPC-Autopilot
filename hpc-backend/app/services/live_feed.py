"""Authenticated, read-only dashboard feed. Release DB connections between reads."""
import asyncio,json,time
from datetime import datetime,timezone
from fastapi import Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from app.database import SessionLocal
from app.models.tables import Admin,Incident,ApprovalRequest,ClusterNode
from app.services.session_auth import sessions,valid_session

def snapshot(admin):
    with SessionLocal() as db:
        if not db.query(Admin).filter_by(admin_id=admin,role='ADMIN').first():
            return None
        now=datetime.now(timezone.utc)
        items=db.query(Incident,ClusterNode.node_name).outerjoin(
            ClusterNode,ClusterNode.node_id==Incident.node_id).filter(
            Incident.resolved_at.is_(None),Incident.status!='RESOLVED').order_by(Incident.incident_id.desc()).all()
        approvals=db.query(ApprovalRequest).join(Incident,Incident.incident_id==ApprovalRequest.incident_id).filter(
            Incident.resolved_at.is_(None),Incident.status=='INVESTIGATING',
            ApprovalRequest.approval_status=='PENDING',ApprovalRequest.expires_at>now
        ).order_by(ApprovalRequest.approval_id.desc()).all()
        return dict(incidents=[dict(id=i.incident_id,node=n,kind=i.incident_type,status=i.status,
            detected=i.detected_at.isoformat(),description=(i.description or '')[:350]) for i,n in items],
            approvals=[dict(approval_id=a.approval_id,incident_id=a.incident_id,requested_action=a.requested_action,
            comment=a.comment,approval_status=a.approval_status,expires_at=a.expires_at.isoformat()) for a in approvals])

async def events(token,admin):
    previous=None
    beat=0
    while True:
        session=valid_session(token)
        if not session or session[0]!=admin or session[1]<=time.monotonic():return
        state=await run_in_threadpool(snapshot,admin)
        if state is None or sessions.get(token)!=session:return
        if state!=previous or time.monotonic()>=beat:
            yield json.dumps(dict(state,serverTime=int(time.time()*1000)))+'\n'
            previous=state
            beat=time.monotonic()+5
        await asyncio.sleep(.8)

def install_feed(app):
    @app.get('/api/v1/live-incidents')
    async def feed(request:Request):
        return StreamingResponse(events(request.headers['authorization'],request.state.operator),
            media_type='application/x-ndjson',headers={'X-Accel-Buffering':'no','Cache-Control':'no-store'})
