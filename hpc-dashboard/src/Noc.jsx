import {current} from './freshness.mjs';
import {useState,useEffect,useRef} from 'react';
export const groups=[['Cloud Tier (AWS)','cloud-burst','cloud-master','cloud-worker1'],['Local Tier (Multipass)','local-compute','local-node1','local-node2']];
export function tone(s=''){
 const v=(s||'').toUpperCase();
 if(/DOWN|FAIL|ERROR|CRITICAL|NOT_RESPONDING|TIMEOUT|OUT_OF_MEMORY|\*/.test(v))return 'red';
 if(/STALE|UNKNOWN|DEGRADED|DRAIN|PEND|WAIT|REVIEW|CONFIGURING/.test(v))return 'amber';
 if(/ALLOC|RUNNING|MIXED|COMPLETING/.test(v))return 'cyan';
 if(/^(IDLE|HEALTHY|SUCCESS|COMPLETED|RESOLVED|ACTIVE)$/.test(v))return 'green';
 return '';
}
export function useTelemetry(api,base){
 const [info,set]=useState({});
 const [,tick]=useState(0);
 useEffect(()=>{const id=setInterval(()=>tick(x=>x+1),1000);return ()=>clearInterval(id)},[]);
 useEffect(()=>{
  let closed=false,t;
  async function fetchData(){
   try{
    const started=Date.now();
    const r=await api(base+'/api/v1/telemetry',{cache:"no-store",signal:AbortSignal.timeout(13000)});
    if(!r.ok)throw Error();
    const v=await r.json();
    if(!closed)set({...v,started,received:v.as_of*1000});
   }catch{if(!closed)set({error:true})}
   if(!closed)t=setTimeout(fetchData,3500);
  }
  fetchData();return ()=>{closed=true;clearTimeout(t)};
 },[base]);
 return current(info,Date.now());
}
export function Delivery({info}){
 const data=info.fabric?.delivery;
 return <section className="panel" aria-label="Notification delivery">
 <h2>Notification delivery</h2>
 <small>Alertmanager totals since restart · Attempts include ongoing sends. Receipt and reads are unconfirmed.</small>
 {['slack','telegram'].map(key=>{
 const row=data?.[key];
 return <div className="svc" key={key} style={{flexWrap:'wrap',gap:8,paddingBlock:8}}>
 <strong>{key==='slack'?'Slack':'Telegram'}</strong>
 {row?<code className={row.failed?'red':row.request_errors?'amber':''}>
 {row.attempts} attempts · {row.failed} failed · {row.request_errors} request errors
 </code>:<span className="amber">Counters unavailable</span>}</div>
 })}
 </section>
}
const ms=x=>x==null?'—':(x<10?x.toFixed(2):x.toFixed(0))+' ms';
const max=a=>a.length?ms(Math.max(...a)):'—';
const gb=x=>(x/1073741824).toFixed(1);
export function Fabric({info}){
 const {rtt={},nfs={},targets}=info.fabric||{};
 const sync=Object.values(info.nodes||{}).filter(n=>n.sync===true).length;
 const cell=(name,value,hint,c)=><div><small>{name}</small><b className={c}>{value}</b><em>{hint}</em></div>;
 return <section className="fabric">
 {cell('Tailscale RTT',max(Object.values(rtt)), 'Peak · '+Object.keys(rtt).length+'/3 peers','')}
 {cell('NFS /hpc_share',max(Object.values(nfs)), 'Peak · '+Object.keys(nfs).length+'/3 probes','')}
 {cell('Chrony sync',info.received?sync+' / 4':'—','Synced clocks',sync===4?'green':info.received?'amber':'')}
 {cell('Prometheus',targets?.join(' / ')||'—','Targets up',targets?(targets[0]===targets[1]?'green':'red'):'')}
 </section>
}
function Meter({name,pair,value}){
 const p=pair?pair[1]?100*pair[0]/pair[1]:null:value;
 return <div className="meter"><span>{name}</span><div className="track"><div style={{width:Math.min(100,Math.max(0,p||0))+'%'}}/></div>
 <b>{p==null?pair?.[1]===0?'Off':'—':p.toFixed(1)+'%'}</b><small>{pair?.[1]?gb(pair[0])+' / '+gb(pair[1])+' GiB':name==='CPU'?'Utilization':''}</small></div>
}
function Node({name,d,inventory,f,h}){
 const state=h?.status||'UNKNOWN';
 const ip=d?.mesh||inventory?.ip_address;
 const stat=(label,value,cl='')=><div><small>{label}</small><b className={cl}>{value??'—'}</b></div>;
 return <article className="node">
 <header><h3>{name}</h3><span className={'pill '+tone(state)}>● {state}</span></header>
 <div className="address"><span>{name==='cloud-master'?'Controller':'Compute'}</span> <code>{ip||'—'}</code></div>
 <div className="address"><span>{h?.reason||"No current status"}</span><code>{d?Math.floor(d.age)+"s ago":"—"}</code></div>
 {d?<><div className="hardware">{d.os} · {d.arch}<br/>{d.kernel} · {d.usage.length-1} vCPU</div>
 <Meter name="CPU" value={d.usage[0]}/><Meter name="RAM" pair={d.mem}/><Meter name="Swap" pair={d.swap}/><Meter name="Root" pair={d.disk}/>
 <div className="stats">{stat('Load 1m',d.load[0])}{stat('Processes',d.procs)}{stat('Users',d.users)}{stat('Updates',d.updates,d.updates?'amber':'')}</div>
 <details><summary>Node details <span>{Math.floor(d.up/86400)}d {Math.floor(d.up/3600)%24}h uptime</span></summary>
 <div className="extra">{stat('Processor',d.model)}{stat('Temperature',d.temp)}{stat('Load 5m / 15m',d.load.slice(1).join(' / '))}{stat('Free disk',gb(d.free)+' GiB')}{stat('Tailscale RTT',ms(f.rtt?.[name]))}{stat('NFS lookup',ms(f.nfs?.[ip]))}{stat('Chrony',d.sync==null?'Unknown':d.sync?'Synced':'Check')}{stat('Restart',d.reboot?'Required':'Not flagged',d.reboot?'amber':'')}
 {d.usage.slice(1).map((x,i)=><div key={i}>CPU {i} · {x??'—'}%</div>)}</div>
 {Object.entries(d.services).map(([k,v])=><div className="svc" key={k}>{k}<span className={v==='active'?'green':'red'}>{v}</span></div>)}
 </details></>:<p>Waiting for fresh node telemetry…</p>}
 </article>
}
export function Tiers({nodes,info}){
 return <div className="tiers">{groups.map(([title,partition,...names])=><section key={title}>
 <div className="tier"><h2>{title}</h2><code>{partition}</code></div>
 <div className="pair">{names.map(name=><Node key={name} name={name} h={info.health?.[name]} d={info.nodes?.[name]} f={info.fabric||{}} inventory={nodes.find(n=>n.node_name===name)}/>)}</div>
 </section>)}</div>
}
export function Decision({choice,close,send,busy,feed}){
 const dialog=useRef(null);
 useEffect(()=>{dialog.current.showModal()},[]);
 const {req,action}=choice;
 const valid=feed.status==='Live'&&feed.pending.some(x=>x.approval_id===req.approval_id);
 return <dialog ref={dialog} onCancel={e=>{e.preventDefault();if(!busy)close()}}><form onSubmit={e=>{e.preventDefault();if(valid&&!busy)send()}}>
 <small>INC-{req.incident_id} / REQUEST {req.approval_id}</small><h2>{action==='approve'?'Approve & execute':'Reject repair'}</h2>
 <p>{req.requested_action}</p><p>{req.comment}</p>
 {!valid&&<p role="alert">Request expired, decided or disconnected.</p>}
 <button type="button" autoFocus disabled={busy} onClick={close}>Cancel</button> <button className="btn-approve" disabled={!valid||busy}>Confirm {action==='approve'?'approval':'rejection'}</button></form></dialog>
}
