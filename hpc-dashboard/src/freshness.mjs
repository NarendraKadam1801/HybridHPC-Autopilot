export function current(raw,now){
 if(!raw.received)return raw;
 const elapsed=(now-raw.started)/1000;
 if(!(elapsed>=0 && elapsed<15))return {error:true};
 const nodes={},health={};
 for(const [name,d] of Object.entries(raw.nodes||{})){
   if(d.ttl>elapsed)nodes[name]={...d,age:d.age+elapsed};
 }
 for(const [name,s] of Object.entries(raw.health||{})){
   health[name]=s.ttl>elapsed?s:{status:'STALE',reason:s.status==='STALE'?s.reason:'Waiting for fresh monitoring'};
 }
 const fabric=raw.fabric?.ttl>elapsed?{...raw.fabric}:{};
 if(!(fabric.target_ttl>elapsed))delete fabric.targets;
 if(!(fabric.nfs_ttl>elapsed && fabric.target_ttl>elapsed))delete fabric.nfs;
 return {...raw,nodes,health,fabric};
}
