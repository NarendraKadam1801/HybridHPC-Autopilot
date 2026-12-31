import {useState} from 'react'
import './insights.css'
function download(d){
 const url=URL.createObjectURL(new Blob([JSON.stringify({snapshotUTC:new Date(d.at*1000),incidents:d.events},null,2)],{type:'application/json'}))
 const a=document.createElement('a')
 a.href=url
 a.download='incident-timeline-'+d.at+'.json'
 a.click()
 setTimeout(()=>URL.revokeObjectURL(url),5000)
}
export default function Insights({info}){
 const [key,select]=useState('CPU %')
 const d=info.insights
 if(!d?.at)return <p className="ins">History unavailable · waiting for a fresh snapshot</p>
 const g=d.graphs[key]||{}
 const scale=!key.endsWith('%')?Math.max(1,...Object.values(g).flat().filter(Number.isFinite)):100
 const reports=d.events.filter(r=>r.diagnosis)
 const n=reports.filter(r=>r.reviewed).length
 return <details className="ins">
 <summary>Operations history · Backups &amp; reports <small>{new Date(d.at*1000).toISOString().slice(11,19)} UTC · {d.checks.filter(c=>c.state==='Passed'&&c.active).length}/4 checks current</small></summary>
 <div className="mesh"><strong>cloud-master · {info.health?.['cloud-master']?.status||'Unknown'}</strong>
 {Object.entries(d.addresses||{}).filter(([name])=>name!=='cloud-master').map(([name,ip])=>{
 const r=info.fabric?.rtt?.[name], nfs=info.fabric?.nfs?.[ip]
 return <div key={name}><b>↳ {name}</b> · {info.health?.[name]?.status||'Unknown'}<br/>
 RTT {r==null?'—':r.toFixed(1)} ms · NFS {nfs==null?'—':nfs.toFixed(2)} ms</div>
 })}</div>
 <div className="igroup"><section><h3>Controller → workers</h3>
 <select aria-label="Historical metric" value={key} onChange={e=>select(e.target.value)}>{['CPU %','RAM %','NFS ms','Scrape %','Scrape transitions'].map(k=><option key={k}>{k}</option>)}</select>
 <p>{key.startsWith('Scrape')?'7 days · 168-minute windows':'Last hour · 1-minute intervals'} · gaps indicate missing samples · scale 0–{Math.ceil(scale)}</p>
 {!d.graphs[key]&&'Metric unavailable'}
 {Object.entries(g).map(([host,row])=><div className="itrace" key={host}>
 <span>{host} · {info.health?.[host]?.status||'Unknown'}</span><b>{row[60]??'—'} {key}</b>
 <svg viewBox="0 0 300 44" preserveAspectRatio="none" aria-label={host+' '+key} role="img">
 {row.map((v,i)=>v==null?null:<line key={i} x1={5*i} x2={5*i} y1="43" y2={41-39*v/scale} stroke="#38BDF8" strokeWidth="3"><title>{new Date((d.at-(60-i)*(key==='Scrape %'?10080:60))*1000).toISOString()} · {v}</title></line>)}</svg></div>)}</section>
 <section><h3>Local protection</h3>
 {d.checks.map(c=><div className="itrace" key={c.title}>{c.title}<b style={{color:c.state==='Passed'&&c.active?'#10B981':'#F59E0B'}}>{c.state}</b>
 <small>{c.hours??'—'} h ago · Timer {c.active==null?'unknown':c.active?'active':'inactive'}</small></div>)}
 <p>Off-site transfer paused</p>
 <h3>Diagnosis review</h3>
 <p>{reports.length} incidents with RCA · {n} with a decision ({reports.length?Math.round(n*100/reports.length)+'%':'—'}) · {reports.filter(r=>r.closed).length} closed</p>
 <p>{reports.filter(r=>r.verifications>0).length} with verification records. Diagnostic accuracy requires independent labels.</p>
 <button type="button" onClick={()=>download(d)}>Export {d.events.length} redacted timelines ↓</button>
 </section>
 <section><h3>Job attempts · all history</h3>
 {d.jobs.map(([name,total,ok,failed,delay,hours])=><div key={name} className="itrace">{name}<b>{total} attempts</b><small>{ok} completed · {failed} failures · {total-ok-failed} other<br/>Mean wait for started jobs {delay??'—'} s<br/>Recorded allocation {hours??'—'} CPU h</small></div>)}
 </section></div></details>
}
