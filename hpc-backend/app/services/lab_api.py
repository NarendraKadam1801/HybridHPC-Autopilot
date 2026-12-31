"""One local disposable rehearsal at a time, bound to the initiating session."""
import hashlib,json,secrets,subprocess,sys,threading,time
from pathlib import Path
from fastapi import Depends,HTTPException,Request
from app.database import get_db
from app.services.session_auth import authenticate

base=Path.home()/'hpc-showcase'/'showcase'
guard=threading.Lock()
current={}
last_live=None

def live_execute(job):
    backend=Path.home()/'hpc-backend'
    try:
        env={'HOME':str(Path.home()),'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','PYTHONPATH':str(backend)}
        with subprocess.Popen([sys.executable,'-B','-u',str(base/'live_dashboard.py')],
                              cwd=backend,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL,text=True,env=env) as proc:
            for line in proc.stdout:
                with guard:
                    job['output']=(job['output']+line)[-18000:]
            rc=proc.wait()
        with guard:
            job['status']={0:'Verified',2:'Review delivery or AI'}.get(rc,'Stopped')
            if rc not in (0,2) and 'Stopped:' not in job['output']:
                job['output']+='Run incomplete. Check Slurm and incident status.\n'
    except Exception:
        with guard:job.update(status='Stopped',output='Runner unavailable. Check backend logs.')

def owner(request:Request,db=Depends(get_db)):
    authenticate(request,db,'lab')
    return hashlib.sha256(request.headers['authorization'].encode()).digest()

def execute(job):
    live=job["key"].startswith("worker-")
    proc=None
    try:
        proc=subprocess.Popen([sys.executable,'-B','-u',str(base/('worker_drill.py' if live else 'web_run.py')),job['key'].removeprefix('worker-')],
            cwd=Path.home()/'hpc-backend' if live else base,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,
            env={'HOME':str(Path.home()),'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','PYTHONPATH':str(Path.home()/'hpc-backend')})
        for line in proc.stdout:
            with guard:
                if line.startswith('APPROVE '):
                    job.update(status='Review',pipe=proc.stdin,code=line.strip()[8:],deadline=time.monotonic()+(73 if live else 115))
                    continue
                if line.strip() in ('verified','declined'):
                    job['result']=line.strip()
                job['output']=(job['output']+line)[-18000:]
        rc=proc.wait(timeout=5)
        with guard:
            job['status']={'verified':'Verified','declined':'Declined'}.get(job.get('result'),'Failed') if rc==0 else 'Failed'
    except Exception:
        with guard:job['status']='Failed'
    finally:
        if proc and proc.stdin:proc.stdin.close()

def view():
    return {k:v for k,v in current.items() if k in ('id','key','output','status') or (k=='code' and current['status']=='Review')}

def install_lab(app):
    @app.post('/api/v1/lab/live-cpu')
    def live(body:dict,user=Depends(owner)):
        global last_live
        if body!={'confirm':'LIVE CPU'}:raise HTTPException(400,'Confirm live CPU first')
        with guard:
            if current.get('status') in ('Running','Review'):raise HTTPException(409,'Another exercise is active')
            if last_live is not None and time.monotonic()-last_live<60:
                raise HTTPException(429,'Wait one minute between live starts')
            last_live=time.monotonic()
            current.clear()
            current.update(id=secrets.token_hex(16),key='Live CPU',user=user,status='Running',output='Checking Slurm, Prometheus and Alertmanager…\n')
            threading.Thread(target=live_execute,args=(current,),daemon=True).start()
            return view()

    @app.post('/api/v1/lab/worker/{key}')
    def worker(key:str,body:dict,user=Depends(owner)):
        global last_live
        if key not in ('link','exit42') or body!={'confirm':'LIVE '+key}:
            raise HTTPException(400,'Unknown or unconfirmed live drill')
        with guard:
            if current.get('status') in ('Running','Review'):raise HTTPException(409,'Another exercise is active')
            if last_live is not None and time.monotonic()-last_live<60:
                raise HTTPException(429,'Wait one minute between live starts')
            last_live=time.monotonic()
            current.clear()
            current.update(id=secrets.token_hex(16),key='worker-'+key,user=user,status='Running',output='Checking local-node1 and scheduler…\n')
            threading.Thread(target=execute,args=(current,),daemon=True).start()
            return view()

    @app.post('/api/v1/lab/start/{key}')
    def start(key:str,user=Depends(owner)):
        if key not in {l.split('|')[0] for l in (base/'symptoms.txt').read_text().splitlines()}:
            raise HTTPException(400,'Unknown isolated scenario')
        with guard:
            if current.get('status') in ('Running','Review'):raise HTTPException(409,'Another lab is running')
            job=dict(id=secrets.token_hex(16),key=key,user=user,status='Running',output='',created=time.monotonic())
            current.clear()
            current.update(job)
            threading.Thread(target=execute,args=(current,),daemon=True).start()
            return view()

    @app.get('/api/v1/lab/current')
    def status(user=Depends(owner)):
        with guard:return view() if current.get('user')==user else {}

    @app.post('/api/v1/lab/{rid}/{decision}')
    def decide(rid:str,decision:str,body:dict,user=Depends(owner)):
        with guard:
            if current.get('user')!=user or current.get('id')!=rid or current.get('status')!='Review':
                raise HTTPException(409,'Preview no longer available')
            if decision not in ('approve','decline') or body.get('code')!=current['code'] or time.monotonic()>current['deadline']:
                raise HTTPException(409,'Invalid or expired preview')
            current['status']='Running'
            current['pipe'].write(('APPLY '+current['code'] if decision=='approve' else '')+'\n')
            current['pipe'].flush()
            return view()
