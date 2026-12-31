from datetime import datetime
"""Single shared read-only collector for the NOC. No client-selected targets."""
import json,time,subprocess,shlex,threading,re,os,math
from pathlib import Path
import httpx
from fastapi import Request,HTTPException
from app.services import delivery, insights

PROBE="""
import runpy,json,re
c=runpy.run_path(str(__import__('pathlib').Path.home()/'hpc-console'))
for d in c['stream']():
    upd=c['read']('/var/lib/update-notifier/updates-available')
    m=re.search(r'(?m)^([0-9]+) updates? can be applied immediately',upd)
    d['updates']=int(m[1]) if m else None
    chron=c['run']('chronyc','tracking')
    d['sync']=('Normal' in chron.split('Leap status')[-1]) if 'Leap status' in chron else None
    print(json.dumps(d),flush=True)
"""
env={'HOME':str(Path.home()),'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'}
stopped=threading.Event()
samples={}
fabric={}
processes={}
def watch(name):
    argv=['/usr/bin/python3','-Bu','-c',PROBE]
    if name!='cloud-master':
        argv=['ssh','-nT','-oBatchMode=yes','-oStrictHostKeyChecking=yes','-oConnectTimeout=6',
              '-oServerAliveInterval=6','-oServerAliveCountMax=2',name,shlex.join(argv)]
    supervise(name,argv)

import select, logging

failures={}
log=logging.getLogger('uvicorn.error')

def record_failure(name,now):
    recent=[v for v in failures.get(name,()) if now-v<300]
    recent.append(now)
    failures[name]=recent[-10:]
    if len(recent)==3:log.warning('%s monitoring disconnected three times in five minutes',name)
    return min(60,8*2**min(3,len(recent)-1))

def lines(pipe,timeout=20):
    buf=b''
    deadline=time.monotonic()+timeout
    while not stopped.is_set():
        left=deadline-time.monotonic()
        if left<=0 or not select.select([pipe],[],[],left)[0]:return
        chunk=os.read(pipe.fileno(),65536)
        if not chunk:return
        buf+=chunk
        while b'\n' in buf:
            line,buf=buf.split(b'\n',1)
            yield json.loads(line)
            deadline=time.monotonic()+timeout
        if len(buf)>262144:return

def supervise(name,argv,timeout=20):
    while not stopped.is_set():
        try:
            with subprocess.Popen(argv,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=env) as proc:
                processes[name]=proc
                try:
                    for row in lines(proc.stdout,timeout):
                        if not isinstance(row,dict) or row.get('host')!=name:break
                        if not -2<=time.time()-float(row.get('stamp',0))<15:break
                        samples[name]=(time.monotonic(),row)
                finally:
                    processes.pop(name,None)
                    proc.terminate()
                    try:proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:proc.kill()
        except (OSError,ValueError,TypeError):pass
        if not stopped.is_set():stopped.wait(record_failure(name,time.monotonic()))

def command(*args):
    try:return subprocess.check_output(args,text=True,timeout=3,env=env,stderr=subprocess.DEVNULL)
    except (subprocess.SubprocessError,OSError):return ''

def poll(inventory):
    global fabric
    while not stopped.is_set():
        f={'rtt':{},'nfs':{},'state':{},'timestamp':time.monotonic()}
        f['observed']=time.time()
        for row in command('sinfo','-h','-N','-o','%N|%P|%T').splitlines():
            if row.count('|')==2:
                name,part,state=row.split('|')
                f['state'][name]=[part.rstrip('*'),state.upper()]
        for n in inventory[1:]:
            for attempt in range(2):
                m=re.search(r'time=([0-9.]+)',command('ping','-n','-c1','-W2',n['ip_address']))
                if m:
                    f['rtt'][n['node_name']]=float(m[1])
                    break
        try:
            with httpx.Client(base_url='http://127.0.0.1:9090/api/v1/',timeout=3,trust_env=False) as c:
                targets=c.get('targets?state=active').raise_for_status().json()['data']['activeTargets']
                active={t['labels']['job']+'/'+t['labels']['instance']:datetime.fromisoformat(t['lastScrape'].replace('Z','+00:00')).timestamp() for t in targets if t['health']=='up'}
                result=c.get('query',params={'query':'timestamp(up == 1)'}).raise_for_status().json()['data']['result']
                f['scrapes']={}
                for x in result:
                    key=x['metric']['job']+'/'+x['metric']['instance']
                    if key in active and active[key]<=time.time():f['scrapes'][key]=min(active[key],float(x['value'][1]))
                f['total']=max(7,len(targets))
                ages=c.get('query',params={'query':'hpc_nfs_last_probe_timestamp_seconds'}).raise_for_status().json()['data']['result']
                f['probe_times']={x['metric']['instance'].split(':')[0]:float(x['value'][1]) for x in ages}
                query='hpc_nfs_lookup_seconds and on(instance) (hpc_nfs_lookup_success == 1) and on(instance) (time()-hpc_nfs_last_probe_timestamp_seconds < 180) and on(instance) (time()-hpc_nfs_last_probe_timestamp_seconds >= 0) and on(instance) (up == 1)'
                for x in c.get('query',params={'query':query}).raise_for_status().json()['data']['result']:
                    ms=float(x['value'][1])*1000
                    if math.isfinite(ms) and ms>=0 and 'cluster-nodes/'+x['metric']['instance'] in f['scrapes']:f['nfs'][x['metric']['instance'].split(':')[0]]=ms
                changes=c.get('query',params={'query':'changes(up{job=~"cluster-nodes|slurm-cluster"}[5m]) >= 5'}).raise_for_status().json()['data']['result']
                f['unstable']=[x['metric']['instance'].split(':')[0] for x in changes]
        except (httpx.HTTPError,KeyError,ValueError,TypeError,IndexError,AttributeError):pass
        f["delivery"]=delivery.read()
        fabric=f
        stopped.wait(8)

def snapshot(inventory):
    f=fabric
    rows=samples.copy()
    now=time.time()
    tick=time.monotonic()
    remaining=30-(tick-f.get('timestamp',-100))
    if remaining<=0:f={}
    fresh={k:v for k,v in f.get('scrapes',{}).items() if 0<=now-v<35}
    head=inventory[0]['ip_address']
    scheduler=fresh.get('slurm-cluster/'+head+':9341')
    nodes={}
    health={}
    for spec in inventory:
        name,ip=spec['node_name'],spec['ip_address']
        master=name=='cloud-master'
        ts,d=rows.get(name,(-100,{}))
        stamp=d.get('stamp')
        probe=0
        if (d.get('host')==name and d.get('mesh')==ip and isinstance(stamp,(float,int))
                and -2<=now-stamp<15 and 0<=tick-ts<15):
            probe=min(15-(tick-ts),15-(now-stamp))
            nodes[name]=dict(d,age=max(0,now-stamp),ttl=probe)
        source=fresh.get('cluster-nodes/'+ip+':9100')
        state=f.get('state',{}).get(name,[None,None])[1]
        status='STALE'
        reason='Missing or expired node sample'
        seen=None
        ttl=max(0,remaining)
        if state and ('*' in state or state.startswith(('DOWN','DRAIN','FAIL'))):
            status,reason=state,'Slurm reports '+state
        elif probe:
            ttl=min(ttl,probe)
            services=d.get('services',{})
            required=['munge','tailscaled','chrony','prometheus-node-exporter']
            required+=['slurmctld','slurmdbd','prometheus','hpc-backend','hpc-ai-worker','hpc-alertmanager','nfs-server','PostgreSQL (API)'] if master else ['slurmd']
            bad=[k for k in required if services.get(k)!='active']
            if bad or d.get('sync') is not True:
                status,reason='DEGRADED',('Check '+', '.join(bad)) if bad else 'Clock sync unconfirmed'
            elif not source or not scheduler:
                reason=('Node' if not source else 'Slurm')+' exporter unavailable or stale'
            elif not f.get('state') or (not master and not state):
                reason='No fresh Slurm response'
            else:
                ttl=min(ttl,35+source-now,35+scheduler-now)
                status='HEALTHY' if master else state
                reason='Sources verified'
                if status in ('HEALTHY','IDLE','ALLOCATED','ALLOC','MIXED','COMPLETING'):
                    seen=min(now,stamp,source,scheduler,f['observed'])
                else:reason='Check Slurm state'
        retries=sum(tick-v<300 for v in failures.get(name,()))
        if retries>=3 or ip in f.get('unstable',[]):
            warning='Repeated probe disconnects' if retries>=3 else 'Unstable exporter'
            if seen is not None:
                status,reason,seen='DEGRADED',warning+' in last 5 min',None
            else:reason+=' · '+warning
        health[name]=dict(status=status,reason=reason,seen=seen,ttl=ttl)
    public={k:f[k] for k in ('state','rtt','nfs','delivery') if k in f}
    if 'total' in f:
        public['nfs']={ip:v for ip,v in public['nfs'].items() if 'cluster-nodes/'+ip+':9100' in fresh and 0<=now-f.get('probe_times',{}).get(ip,0)<180}
        public['nfs_ttl']=min([180+f['probe_times'][ip]-now for ip in public['nfs']] or [remaining])
        public['targets']=[len(fresh),f['total']]
        public['target_ttl']=min([35+v-now for v in fresh.values()] or [remaining])
    public['ttl']=max(0,remaining)
    return dict(nodes=nodes,health=health,fabric=public,as_of=now,insights=insights.current())

def install(app,inventory):
    @app.on_event('startup')
    def start():
        stopped.clear()
        threading.Thread(target=insights.watch,args=(stopped,),daemon=True).start()
        for n in inventory:threading.Thread(target=watch,args=(n['node_name'],),daemon=True).start()
        threading.Thread(target=poll,args=(inventory,),daemon=True).start()
    @app.on_event('shutdown')
    def end():
        stopped.set()
        for p in processes.copy().values():p.terminate()
    @app.get('/api/v1/telemetry')
    def telemetry(request:Request):
        if not getattr(request.state,'operator',None):raise HTTPException(401,'Sign in')
        return snapshot(inventory)
