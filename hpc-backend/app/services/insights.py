"""Read-only aggregate dashboard data. No user-selected queries or destinations."""
import math,time,subprocess,httpx
from sqlalchemy import text
from app.database import SessionLocal

hosts={'192.0.2.10':'cloud-master','192.0.2.11':'cloud-worker1','192.0.2.12':'local-node1','192.0.2.13':'local-node2'}
cache={}
queries={
'CPU %':'100*(1-avg by(instance)(rate(node_cpu_seconds_total{job="cluster-nodes",mode="idle"}[2m])))',
'RAM %':'100*(1-node_memory_MemAvailable_bytes{job="cluster-nodes"}/node_memory_MemTotal_bytes{job="cluster-nodes"})',
'NFS ms':'1000*hpc_nfs_lookup_seconds{job="cluster-nodes"}',
'Scrape transitions':'changes(up{job="cluster-nodes"}[168m])',
'Scrape %':'100*avg_over_time(up{job="cluster-nodes"}[168m])'}
checks={'Archive':('backup_check','backup_archive',30,'daily'),'PostgreSQL restore':('backup_drill','backup_drill',192,'backup-drill'),'MariaDB restore':('accounting_drill','accounting_drill',192,'accounting-drill'),'Shared files':('share_backup','share_backup',30,'share-backup')}
def series(rows,start,step):
    out={h:[None]*61 for h in hosts.values()}
    for row in rows:
        h=hosts.get(row['metric']['instance'].split(':')[0])
        if h:
            for t,v in row['values']:
                i=round((t-start)/step)
                if 0<=i<=60 and math.isfinite(float(v)):out[h][i]=round(float(v),2)
    return out

def collect():
    now=int(time.time())
    data=dict(at=now,graphs={},checks=[],addresses={v:k for k,v in hosts.items()})
    with httpx.Client(base_url='http://127.0.0.1:9090/api/v1/',timeout=4,trust_env=False) as c:
        for name,q in queries.items():
            step=10080 if name.startswith('Scrape') else 60
            start=now-60*step
            try:
                r=c.get('query_range',params=dict(query=q,start=start,end=now,step=step))
                data['graphs'][name]=series(r.raise_for_status().json()['data']['result'],start,step)
            except Exception:continue
        try:
            rows=c.get('query',params={'time':now,'query':'{__name__=~"hpc_(backup|share_backup|accounting_drill)_.*",instance="192.0.2.10:9100"}'}).raise_for_status().json()['data']['result']
            values={r['metric']['__name__']:float(r['value'][1]) for r in rows if 0<=now-r['value'][0]<60 and math.isfinite(float(r['value'][1]))}
        except Exception:values={}
        for title,(flag,stamp,limit,timer) in checks.items():
            try:active=subprocess.run(['systemctl','is-active','--quiet','hpc-'+timer+'.timer'],timeout=2).returncode==0
            except Exception:active=None
            ok=values.get('hpc_'+flag+'_success')
            when=values.get('hpc_'+stamp+'_timestamp_seconds')
            age=round((now-when)/3600,2) if when and when<=now else None
            valid=flag!='backup_check' or 0<=now-values.get('hpc_backup_check_timestamp_seconds',0)<1800
            state='Failed' if ok==0 else 'Unknown' if age is None or ok!=1 or not valid else 'Overdue' if age>limit else 'Passed'
            data['checks'].append(dict(title=title,hours=age,state=state,active=active))
    with SessionLocal() as db:
        db.execute(text('SET TRANSACTION READ ONLY'))
        db.execute(text("SET LOCAL statement_timeout = '3s'"))
        data['jobs']=[list(row) for row in db.execute(text("""
          SELECT CASE WHEN partition_name in ('cloud-burst','local-compute') THEN partition_name ELSE 'Other / mixed' END,
          count(*),count(*) filter(where job_state='COMPLETED'),
          count(*) filter(where job_state in ('FAILED','OUT_OF_MEMORY','TIMEOUT','NODE_FAIL')),
          round(avg(extract(epoch from start_time-submit_time)) filter(where start_time>=submit_time))::bigint
          ,round(sum(extract(epoch from end_time-start_time) *
          substring(allocated_tres::text from '(?:^|,)cpu=([0-9]+)')::numeric)
          filter(where end_time>=start_time)/3600,2)::float
          FROM hpc_job_attempts GROUP BY 1 ORDER BY 1"""))]
        data['events']=[dict(r) for r in db.execute(text("""
          SELECT incident_id, CASE WHEN incident_type ~ '^[A-Z_]{1,60}$' THEN incident_type ELSE 'OTHER' END AS kind,
          (select count(*) from anomaly_detections a where a.incident_id=i.incident_id) AS observations,
          (select count(*) from verification_results v join playbook_executions p using(execution_id) where p.incident_id=i.incident_id) AS verifications,
          (select count(*) from rca_reports r where r.incident_id=i.incident_id) AS reports,
          detected_at::text AS opened,resolved_at::text AS closed,
          (select min(created_at)::text from rca_reports r where r.incident_id=i.incident_id) AS diagnosis,
          (select min(decided_at)::text from approval_requests a where a.incident_id=i.incident_id and approval_status in ('APPROVED','REJECTED')) AS reviewed
          FROM incidents i ORDER BY incident_id DESC LIMIT 500""")).mappings()]
    return data

def watch(stop):
    global cache
    while not stop.is_set():
        try:cache=collect()
        except Exception:cache={}
        stop.wait(60)

def current():
    d=cache
    return d if 0<=time.time()-d.get('at',0)<120 else {}
