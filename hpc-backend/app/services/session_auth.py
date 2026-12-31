from starlette.concurrency import run_in_threadpool
from app.services import phone_guard
import hashlib,hmac,secrets,time,threading,json
from pathlib import Path
from fastapi import HTTPException,Request,Depends
from fastapi.responses import JSONResponse,FileResponse
from pydantic import BaseModel,Field
from app.database import get_db
from app.models.tables import Admin
ORIGINS=['http://192.0.2.10:3000']
MAC='192.0.2.14'
sessions={}
failures=[]
lock=threading.Lock()
class Login(BaseModel):
    username:str=Field(max_length=64)
    password:str=Field(max_length=256)

def authenticate(request,db,scope):
    admin=getattr(request.state,'operator',None)
    if not admin or not db.query(Admin).filter_by(admin_id=admin,role='ADMIN').first():
        raise HTTPException(401,'Sign in again')
    return admin

def credentials(uid=1):
    path=Path.home()/'.config/hpc-login.json'
    if uid!=1:
        if type(uid)!=int or uid<=1:raise ValueError('Invalid identity')
        path=path.with_name(f'hpc-login-{uid}.json')
    if path.is_symlink() or path.stat().st_mode & 0o077 or path.stat().st_uid!=__import__('os').getuid():
        raise ValueError('Unsafe credential file')
    data=json.loads(path.read_text())
    if data['id']!=uid:raise ValueError('Unexpected identity')
    return data

def valid_session(token):
    row=sessions.get(token)
    if not row:return None
    try:
        if time.monotonic()<row[1] and hmac.compare_digest(row[2],credentials(row[0])['digest']):
            return row
    except (OSError,ValueError,KeyError,TypeError):
        pass
    sessions.pop(token,None)
    return None

def install(app):
    credentials()
    @app.middleware('http')
    async def gate(request,call_next):
        path=request.url.path
        origin=request.headers.get('origin')
        client=request.client.host
        if path=='/health':
            return await call_next(request)
        internal=(client=='127.0.0.1' and not origin and request.headers.get('host') in ('localhost:8000','127.0.0.1:8000') and
            (request.method,path) in {('GET','/api/v1/approvals'),('POST','/api/v1/sync/nodes'),('POST','/api/v1/sync/jobs')})
        if not internal:
            if (origin not in ORIGINS or request.headers.get('host')!='192.0.2.10:8000'
                or (client!=MAC and not await run_in_threadpool(phone_guard.allowed,client))):
                return JSONResponse({'detail':'Private dashboard only'},403)
            if not (request.method=='POST' and path=='/api/v1/login'):
                token=request.headers.get('authorization','')
                row=valid_session(token)
                if not row:
                    return JSONResponse({'detail':'Sign in again'},401)
                request.state.operator=row[0]
        response=await call_next(request)
        response.headers['Cache-Control']='no-store'
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['X-Frame-Options']='DENY'
        return response

    @app.post('/api/v1/login')
    def login(data:Login,db=Depends(get_db)):
        with lock:
            now=time.monotonic()
            failures[:]=[t for t in failures if now-t<300]
            if len(failures)>=5:
                raise HTTPException(429,'Please wait five minutes before retrying.')
            config=credentials()
            if data.username!=config['username']:
                account=db.query(Admin).filter_by(username=data.username,role='ADMIN').one_or_none()
                if account and account.admin_id>1:
                    try:config=credentials(account.admin_id)
                    except (OSError,ValueError,KeyError,TypeError):pass
            digest=hashlib.pbkdf2_hmac('sha256',data.password.encode(),bytes.fromhex(config['salt']),600000)
            if not hmac.compare_digest(digest.hex(),config['digest']) or data.username!=config['username']:
                failures.append(now)
                raise HTTPException(401,'Incorrect username or password.')
            admin=db.query(Admin).filter_by(admin_id=config['id'],role='ADMIN').one_or_none()
            if not admin:raise HTTPException(403,'Administrator unavailable')
            failures.clear()
            for old,row in list(sessions.items()):
                if row[0]==admin.admin_id or row[1]<=now:sessions.pop(old,None)
            token=secrets.token_urlsafe(32)
            sessions['Bearer '+token]=(admin.admin_id,now+3600,config['digest'])
            return {'token':token}

    @app.post('/api/v1/logout')
    async def logout(request:Request):
        sessions.pop(request.headers.get('authorization'),None)
        return {'ok':True}

    @app.get('/api/v1/job-health')
    def reports():
        return FileResponse(Path.home()/'hpc-dashboard/dist/job-health.json',media_type='application/json')
