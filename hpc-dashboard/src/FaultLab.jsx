import {useState,useEffect,useRef} from 'react';
import cases from './lab.json';
import './FaultLab.css';

export default function FaultLab({api,endpoint}){
  const [open,toggle]=useState(false);
  const [job,setJob]=useState({});
  const [error,setError]=useState('');
  const [armed,arm]=useState(false);
  const [decision,decide]=useState('');
  const [busy,setBusy]=useState(false);
  const [search,query]=useState('');
  const [group,choose]=useState('All');
  const [mode,setMode]=useState('live');
  const [hidden,hide]=useState('');
  const panel=useRef(null),seq=useRef(0),posting=useRef(false);
  const active=['Running','Review'].includes(job.status);
  const locked=busy||active;
  const worker=job.key?.startsWith('worker-');
  const live=worker||job.key==='Live CPU';
  const item=cases.find(x=>x.key===job.key?.replace(/^worker-/,''));
  const review=job.status==='Review';
  const verified=job.status==='Verified';
  const visible=job.key&&(active||(!armed&&hidden!==job.id));
  const matches=cases.filter(c=>(group==='All'||c.group===group)&&
    search.toLowerCase().trim().split(/\s+/).every(q=>[c.id,c.key,c.title,c.symptom,c.first,c.group,c.mode,c.impact].join(' ').toLowerCase().includes(q)));

  useEffect(()=>{
    if(busy)return;
    let stopped=false,timer;
    const generation=seq.current;
    async function read(){
      try{
        const r=await api(endpoint+'/current');
        if(!r.ok)throw Error('Unable to load incident status');
        const data=await r.json();
        if(!stopped&&generation===seq.current){
          setJob(data);
          setError(prev=>prev.startsWith('Connection interrupted')?'':prev);
        }
      }catch{
        if(!stopped&&generation===seq.current)setError('Connection interrupted. Rechecking incident status…');
      }
      if(!stopped)timer=setTimeout(read,active?900:5000);
    }
    read();
    return ()=>{stopped=true;clearTimeout(timer)};
  },[busy,active,job.id]);
  async function send(path,key){
    if(posting.current)return;
    decide(key?'':path.endsWith('/approve')?'Resolving and verifying…':'Clearing the test…');
    posting.current=true;seq.current++;
    setBusy(true);setError('');arm(false);
    if(key){hide(job.id||'');setJob({key,status:'Starting',id:'starting'})}
    try{
      const res=await api(endpoint+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(path==='/live-cpu'?{confirm:'LIVE CPU'}:path.startsWith('/worker/')?{confirm:'LIVE '+key.slice(7)}:{code:job.code})});
      const data=await res.json();
      if(!res.ok)throw Error(data.detail||'Request failed');
      setJob(data);hide('');
    }catch(e){setError(e.message);decide('');if(key)setJob({})}
    finally{posting.current=false;setBusy(false)}
  }
  function start(key){
    if(locked)return;
    send(key==='Live CPU'?'/live-cpu':key.startsWith('worker-')?'/worker/'+key.slice(7):'/start/'+key,key);
    requestAnimationFrame(()=>panel.current?.scrollIntoView({block:'nearest'}));
  }
  const title=worker?item.title+' · local-node1':live?'Live CPU · local-node1':item?item.id+' · '+item.title:'';
  const state=review?'Incident detected — action required':verified?'Resolved and verified':
    job.status==='Declined'?'Declined or expired · lab cleared':
    job.status==='Running'?(live?'Live drill in progress':decision?decision:job.output?.includes('DETECTED')?'Incident detected · checking recovery plan':'Starting test'):job.status;
  return <section className="faultlab">
    <button className="labhead" aria-expanded={open} onClick={()=>{arm(false);toggle(!open)}}>
      <strong>Fault lab</strong><span>3 live drills · 48 simulations</span><b>{open?'Close lab −':'Explore scenarios +'}</b>
    </button>
    <div ref={panel}>
      {error&&<p className="laberror" role="alert">{error}</p>}
      {visible&&<section className={'incidentnote '+(verified?'ok':review?'action':'')} key={job.id}>
        <div className="runlabel">{live?'Live cluster':'Test incident'} · {job.id.slice(0,8)}</div>
        <h2>{title}</h2>
        <strong role={review?'alert':'status'}>{state}</strong>
        {worker&&<p>{item.key==='link'?'Remove only the scratch link and check the original bytes.':'Retry with corrected input. The failed job remains in accounting.'}</p>}
        {item&&!live&&<><p>{item.symptom}</p>
          {review&&<p>{item.first} {item.step}</p>}
          {(review||verified)&&<p><b>{verified?'Verified change':'Expected change'}</b> · {item.signal}</p>}
          {verified&&<p>Recovery passed twice. The second run made zero changes. Test data cleared.</p>}</>}
        {review&&<div className="labcmd">
          <button disabled={busy} onClick={()=>send('/'+job.id+'/approve')}>Resolve incident · {item?.id}</button>
          <button disabled={busy} onClick={()=>send('/'+job.id+'/decline')}>Decline</button>
          <span>{worker?'Live worker · decide within 73 seconds':'Approves this test only · expires in under 2 minutes'}</span>
        </div>}

        {job.output&&<details className="labout" open={live||job.status==='Failed'}>
          <summary>Execution log</summary><pre tabIndex={0}>{job.output}</pre>
        </details>}
        {!locked&&<button className="labdismiss" onClick={()=>hide(job.id)}>Dismiss result</button>}
      </section>}
    </div>
    {open&&<div className="labbody">
      <div className="labmodes">{['live','test'].map(m=><button key={m} aria-pressed={mode===m} onClick={()=>{setMode(m);arm(false);if(!active)hide(job.id)}}>{m==='test'?'Isolated simulations':'Live cluster'}</button>)}</div>
      {mode==='live'?<div className="livecard">
        <strong>Live cluster · local-node1</strong>
        <p>Each click submits a real Slurm workload on an idle worker. Wait at least one minute between starts. Other scenarios are simulations.</p>
        <div className="lablist symptoms">
          <button disabled={locked} onClick={()=>start('worker-exit42')}><b>31 · Job fails with exit code 42</b><span>Submit invalid input. Resolve runs a corrected job and checks Slurm accounting.</span></button>
          <button disabled={locked} onClick={()=>start('worker-link')}><b>46 · Scratch link points to a protected file</b><span>Create a private temporary link on the worker. Resolve removes it and verifies the file. Automatic cleanup after 75 seconds.</span></button>
          <button disabled={locked} onClick={()=>arm(true)}><b>16 · CPU pressure</b><span>Review before starting real load for up to 100 seconds with Gemini, Slack, Telegram and automatic recovery.</span></button>
        </div>
        {armed&&<div className="labcmd">
          <button disabled={locked} onClick={()=>start('Live CPU')}>Start live CPU and send alerts</button>
          <button onClick={()=>arm(false)}>Cancel</button>
        </div>}
      </div>:<>
      <p>Click a symptom to start its isolated test. Resolve it in the notification above. Production workers and alert channels stay unchanged.</p>
      <div className="labfilters">
        <input aria-label="Search scenarios" placeholder="Search symptoms, e.g. disk, slow, clock…" value={search} onChange={e=>query(e.target.value)}/>
        <select aria-label="Subsystem" value={group} onChange={e=>choose(e.target.value)}>{['All',...new Set(cases.map(x=>x.group))].map(x=><option key={x}>{x}</option>)}</select>
        <span aria-live="polite">{matches.length} matches</span>
      </div>
      {locked&&<p>One test at a time. Check the incident above.</p>}
      <div className="lablist symptoms">{matches.map(x=><button key={x.key} disabled={locked} aria-pressed={visible&&x.key===job.key||false} onClick={()=>start(x.key)}>
        <b>{x.id} · {x.title}</b><span>{x.symptom}</span><small>{x.group} · {x.mode}</small>
      </button>)}</div>
      {!matches.length&&<p>No matching symptoms. Clear your search or select All.</p>}
      </>}
    </div>}
  </section>
}
