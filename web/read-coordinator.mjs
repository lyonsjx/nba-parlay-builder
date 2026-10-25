// Same-origin GETs only. Offers are never time-cached; only simultaneous reads
// share bytes. Caller cancellation cannot abort another subscriber's request.
export function createReadCoordinator(fetcher,{origin,concurrency=3,clock=()=>Date.now(),timeoutMs=45000}={}){
 const flights=new Map(),queue=[],cache=new Map(),recent=[];let active=0,scheduled=false,bytes=0;
 const stats={networkReads:0,coalesced:0,cacheHits:0,cancelled:0,maxActive:0};
 const priority=path=>/^\/api\/(players|tonight|prop-board|live-game|player-explorer|parlay\/advisor)/.test(path)?0:1;
 const response=v=>new Response([204,205,304].includes(v.status)?null:v.body.slice(0),{status:v.status,statusText:v.statusText,headers:v.headers});
 function schedule(){if(scheduled)return;scheduled=true;queueMicrotask(()=>{scheduled=false;pump();});}
 function pump(){
  queue.sort((a,b)=>(clock()-a.queued>5000?-1:a.priority)-(clock()-b.queued>5000?-1:b.priority)||a.queued-b.queued);
  while(active<concurrency&&queue.length){const job=queue.shift();if(!job.clients.size){flights.delete(job.key);continue;}active++;job.started=true;job.startedAt=clock();stats.networkReads++;stats.maxActive=Math.max(stats.maxActive,active);
   void (async()=>{
    try{
     const r=await fetcher(job.request,{signal:job.controller.signal}),body=await r.arrayBuffer(),headers=new Headers(r.headers);headers.delete('content-encoding');headers.delete('content-length');
     const value={body,status:r.status,statusText:r.statusText,headers:[...headers]};
     job.status=r.status;
     // Directory metadata is stable; schedules, odds, live totals, quotes and
     // availability are deliberately excluded from this small memory cache.
     if(job.metadata&&r.ok&&body.byteLength<=1048576){
      const old=cache.get(job.key);if(old)bytes-=old.value.body.byteLength;
      cache.set(job.key,{until:clock()+60000,value});bytes+=body.byteLength;
      while(cache.size>8||bytes>2097152){const [key,item]=cache.entries().next().value;cache.delete(key);bytes-=item.value.body.byteLength;}
     }
     for(const client of job.clients)client.resolve(response(value));
    }catch(e){job.status=e.name||'failed';for(const client of job.clients)client.reject(e);}
    finally{recent.push({path:new URL(job.request.url).pathname.replace(/\/[0-9a-f-]{24,}(?=\/|$)/gi,'/:id'),queueMs:Math.max(0,job.startedAt-job.queued),networkMs:Math.max(0,clock()-job.startedAt),status:job.status});if(recent.length>60)recent.shift();clearTimeout(job.timer);for(const client of job.clients)client.cleanup();job.clients.clear();if(flights.get(job.key)===job)flights.delete(job.key);active--;schedule();}
   })();
  }
 }
 function read(input,init={}){
  const request=new Request(input instanceof Request?input:new URL(input,origin),init);const url=new URL(request.url);
  if(request.method!=='GET'||url.origin!==origin||!url.pathname.startsWith('/api/')||request.headers.has('Authorization'))return fetcher(input,init);
  if(request.signal.aborted)return Promise.reject(request.signal.reason||new DOMException('Cancelled','AbortError'));
  const key=JSON.stringify([request.url,[...request.headers].sort(),request.credentials,request.cache,request.mode]),metadata=url.pathname==='/api/players'&&!url.search&&request.cache!=='reload';
  const hit=metadata&&cache.get(key);if(hit&&hit.until>clock()){stats.cacheHits++;return Promise.resolve(response(hit.value));}
  let job=flights.get(key);
  if(job?.controller.signal.aborted){flights.delete(key);job=null;}
  if(!job){job={key,request,metadata,clients:new Set(),controller:new AbortController(),queued:clock(),priority:priority(url.pathname),started:false};flights.set(key,job);queue.push(job);
   job.timer=setTimeout(()=>{const error=new DOMException('API read exceeded its time limit','TimeoutError');job.controller.abort(error);for(const client of job.clients){client.cleanup();client.reject(error);}job.clients.clear();if(flights.get(key)===job)flights.delete(key);schedule();},timeoutMs);
  }else stats.coalesced++;
  return new Promise((resolve,reject)=>{const client={resolve,reject,cleanup:()=>request.signal.removeEventListener('abort',cancel)};
   const cancel=()=>{if(!job.clients.delete(client))return;stats.cancelled++;client.cleanup();reject(request.signal.reason||new DOMException('Cancelled','AbortError'));if(!job.clients.size){clearTimeout(job.timer);job.controller.abort();if(flights.get(key)===job)flights.delete(key);}};
   job.clients.add(client);request.signal.addEventListener('abort',cancel,{once:true});schedule();
  });
 }
 function cancelPending(){
  const reason=new DOMException('Page left while reading data','AbortError');
  for(const job of flights.values()){clearTimeout(job.timer);for(const client of job.clients){client.cleanup();client.reject(reason);stats.cancelled++;}job.clients.clear();job.controller.abort(reason);}
  flights.clear();queue.length=0;
 }
 return {read,cancelPending,diagnostics:()=>({...stats,active,queued:queue.filter(j=>j.clients.size).length,cachedBytes:bytes,recent:[...recent]})};
}
