import {useEffect,useState} from 'react';

export function useLive(api,url){
  const [feed,set]=useState({incidents:[],approvals:[],status:'Connecting'});
  const [clock,tick]=useState(Date.now);
  useEffect(()=>{
    let stop=false,controller,retry,watch;
    const interval=setInterval(()=>tick(Date.now()),1000);
    async function connect(){
      controller=new AbortController();
      const timeout=()=>{clearTimeout(watch);watch=setTimeout(()=>controller.abort(),16000)};
      timeout();
      try{
        const response=await api(url,{signal:controller.signal});
        if(!response.ok)throw Error();
        const reader=response.body.pipeThrough(new TextDecoderStream()).getReader();
        let buffer='';
        while(!stop){
          const {value,done}=await reader.read();
          if(done||stop)break;
          buffer+=value;
          const lines=buffer.split('\n');
          buffer=lines.pop();
          for(const line of lines){
            const data=JSON.parse(line);
            const received=Date.now();
            tick(received);
            set({...data,offset:data.serverTime-received,status:'Live'});
            timeout();
          }
        }
      }catch{controller.abort()}
      finally{
        clearTimeout(watch);
        if(!stop){
          set(old=>({...old,status:'Reconnecting'}));
          retry=setTimeout(connect,1500);
        }
      }
    }
    connect();
    return ()=>{stop=true;clearInterval(interval);clearTimeout(watch);clearTimeout(retry);controller.abort()};
  },[url]);
  const now=clock+(feed.offset||0);
  return {...feed,now,pending:feed.approvals.filter(a=>Date.parse(a.expires_at)>now)};
}

export function LivePanel({feed}){
  const {pending,incidents,status}=feed;
  const request=pending[0];
  const review=()=>document.getElementById('approval-queue')?.scrollIntoView({block:'start'});
  return <>
    <div className={'live-status '+(request?'needs-review':'')} role={request?'alert':'status'}>
      <strong>{status==='Live'?'● Live':status+' · data may be stale'}</strong>
      {request?<><span>{pending.length} awaiting approval · Incident #{request.incident_id} · {request.requested_action}</span>
      <button onClick={review}>Review request #{request.approval_id}</button></>:<span>{incidents.length} open incidents · {status==='Live'?'No approval pending':'Checking approvals'}</span>}
    </div>
    {incidents.length>0&&<details className="open-incidents">
      <summary>Open incidents · Latest #{incidents[0].id} · {incidents[0].node} · {incidents[0].kind.replaceAll('_',' ')}</summary>
      {incidents.map(i=><article key={i.id}><strong>#{i.id} · {i.node} · {i.kind.replaceAll('_',' ')}</strong>
        <div>{i.status} · Detected {new Date(i.detected).toLocaleString()}</div>
        {i.description}<div>{pending.some(a=>a.incident_id===i.id)?'Approval required':'No pending repair request'}</div></article>)}
    </details>}
  </>
}
