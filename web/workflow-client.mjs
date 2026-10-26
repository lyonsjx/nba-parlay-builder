// Bounded requests and in-memory diagnostics. Never stores ticket payloads.
const events=[];
export function workflowEvents(){return events.map(e=>({...e}));}
function record(value){events.push({at:new Date().toISOString(),...value});if(events.length>60)events.shift();}
export function requestId(){
 if(globalThis.crypto?.randomUUID)return crypto.randomUUID();
 // Correlation/idempotency identity, not an authentication credential.
 return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g,c=>{const n=Math.floor(Math.random()*16);return(c==='x'?n:(n&3)|8).toString(16);});
}
export async function requestJSON(url,{data,signal,timeoutMs=12000,method=data===undefined?'GET':'POST',fetcher=globalThis.fetch}={}){
 const id=requestId(),controller=new AbortController(),start=performance.now();let timedOut=false;
 const cancel=()=>controller.abort(signal?.reason);if(signal?.aborted)cancel();else signal?.addEventListener('abort',cancel,{once:true});
 const timer=setTimeout(()=>{timedOut=true;controller.abort();},timeoutMs);
 try{
  const r=await fetcher(url,{method,cache:'no-store',signal:controller.signal,headers:{'X-Courtside-Request-ID':id,...(data===undefined?{}:{'Content-Type':'application/json'})},...(data===undefined?{}:{body:JSON.stringify(data)})});
  let value;try{value=await r.json();}catch(error){if(error.name==='AbortError')throw error;throw Error(`The server returned an unreadable response (HTTP ${r.status}).`);}
  if(!r.ok){const error=Error(value.error||`Request failed (HTTP ${r.status}).`);error.status=r.status;error.data=value;error.requestId=value.requestId||id;throw error;}
  return value;
 }catch(error){
  if(timedOut){error=Error(`The request timed out after ${Math.ceil(timeoutMs/1000)} seconds. No selections were changed.`);error.name='TimeoutError';}
  if(error.name!=='AbortError')record({path:String(url).split('?')[0],requestId:error.requestId||id,status:error.status||null,error:String(error.message).slice(0,240),durationMs:Math.round(performance.now()-start)});
  throw error;
 }finally{clearTimeout(timer);signal?.removeEventListener('abort',cancel);}
}
export function labStatus(report,waitMs=0){
 const p=report?.progress||{},status=p.outcome||p.status||'queued';
 if(report?.error)return {terminal:true,kind:'failed',message:`Recommendation failed: ${report.error}`};
 if(status==='search-limited')return {terminal:true,kind:status,message:p.message||'Search time limit reached before finding a qualifying ticket. This does not establish that no ticket exists.'};
 const messages={ready:'Recommendations ready.',complete:'Recommendation check completed.',failed:'The recommendation check failed.',unavailable:'Recommendation inputs are unavailable.',deferred:'Recommendation analysis is temporarily deferred.', 'timed-out':'The recommendation check exceeded its time limit.','incomplete-markets':'Loaded markets do not support a qualifying ticket. Missing or stale categories remain unavailable.','no-candidate':'No compatible ticket meets these preferences in the available markets.','select-game':'Select a matchup from Tonight’s Games.'};
 if(status in messages)return {terminal:true,kind:status,message:p.message||messages[status]};
 if(waitMs>=45000)return {terminal:true,kind:'timed-out',message:'This recommendation request exceeded 45 seconds. No ticket was changed; review market coverage or retry.'};
 return {terminal:false,kind:status,message:p.message||`${status==='queued'?'Recommendation queued':status.replaceAll('-',' ')} · ${(waitMs/1000).toFixed(0)}s elapsed`};
}
