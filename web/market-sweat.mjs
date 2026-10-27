// Read-only presentation of the existing conditional historical timing score.
import {esc} from './sports-identity.mjs';
const metrics=new Set(['PTS','REB','AST','FG3M']);
export function timingContext(row){
 const start=Date.parse(row.startsAt);
 if(!/^\d{1,10}$/.test(String(row.playerId))||!metrics.has(row.metric)||!Number.isFinite(start))return null;
 const cutoff=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Toronto',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(start));
 const params={player:String(row.playerId),metric:row.metric,cutoff};
 return {...params,url:'/api/milestone-timing?'+new URLSearchParams(params)};
}
export function sweatView(data,context,threshold){
 if(!context||data?.historicalOnly!==true||data.probabilityModelActive!==false||data.version!=='time-to-milestone-descriptive-v2'||data.playerId!==context.player||data.metric!==context.metric||data.cutoff!==context.cutoff||!Array.isArray(data.profiles))throw Error('Timing evidence did not match this player and game.');
 const matches=data.profiles.filter(r=>r.threshold===Number(threshold));
 if(matches.length!==1)return {score:null,label:'No timing',reason:'No verified timing sample for this exact milestone.'};
 const r=matches[0],s=r.sweat,n=r.n,hits=r.hits;
 if(!Number.isInteger(n)||!Number.isInteger(hits)||n<0||hits<0||hits>n||s?.n!==n||s?.hits!==hits)throw Error('Timing sample could not be verified.');
 const score=s.score,interval=s.gameDateBootstrap95;
 const supported=Number.isFinite(score)&&score>=0&&score<=100&&n>=10&&hits>=5&&Number.isInteger(s.dates)&&s.dates>=10&&s.dates<=n&&s.conditionalOnSuccess===true&&s.experimental===true;
 if(score!==null&&!supported)throw Error('Timing score could not be verified.');
 if(supported&&(!Array.isArray(interval)||interval.length!==2||!interval.every(v=>Number.isFinite(v)&&v>=0&&v<=100)||interval[0]>interval[1]))throw Error('Timing uncertainty could not be verified.');
 return {score:supported?score:null,label:n?'Low sample':'No timing',n,hits,interval:supported?interval:null,median:r.medianCompletionMinutesConditionalOnHit,preQ4:r.checkpointRatesAllEligible?.['End Q3'],overtimeHits:r.overtimeHits,reason:supported?'':s.reason||'Requires 10 verified appearances on 10 dates and 5 hits.',samplePolicy:data.samplePolicy};
}
export function sweatPlaceholder(row){
 const context=timingContext(row);
 return `<button type="button" class="market-sweat" data-sweat="${esc(row.id)}" aria-haspopup="dialog" aria-label="Sweat Score for ${esc(row.name)}, ${row.threshold}+ ${esc(row.metric)}: ${context?'loading historical timing':'timing unavailable'}"><span>Sweat <b>${context?'…':'—'}</b></span><span class="sweat-track" aria-hidden="true"></span><small>${context?'Historical':'No timing'}</small></button>`;
}
export function sweatMarkup(view){
 return `<span>Sweat <b>${view.score==null?'—':Math.round(view.score)}</b></span><span class="sweat-track" aria-hidden="true">${view.score==null?'':`<i style="width:${view.score}%"></i>`}</span><small>${view.score==null?esc(view.label):`Hit ${view.hits}/${view.n}`}</small>`;
}
export function createTimingReader(fetcher,{concurrency=1,ttl=60000,clock=()=>Date.now()}={}){
 const jobs=new Map(),queue=[];let active=0;
 function pump(){
  while(active<concurrency&&queue.length){
   const job=queue.shift();
   if(!job.clients.some(valid=>valid())){jobs.delete(job.url);job.reject(new DOMException('Timing view changed','AbortError'));continue;}
   active++;
   Promise.resolve().then(()=>fetcher(job.url)).then(value=>{job.until=clock()+ttl;job.resolve(value);},error=>{jobs.delete(job.url);job.reject(error);}).finally(()=>{active--;pump();});
  }
 }
 return {read(url,relevant=()=>true){
  let job=jobs.get(url);if(job&&job.until>clock()){job.clients.push(relevant);return job.promise;}
  job={url,clients:[relevant],until:Infinity};job.promise=new Promise((resolve,reject)=>Object.assign(job,{resolve,reject}));jobs.set(url,job);queue.push(job);
  for(const [key,item]of jobs)if(jobs.size>64&&item.until!==Infinity)jobs.delete(key);
  queueMicrotask(pump);return job.promise;
 },invalidate(url){const job=jobs.get(url);if(job&&job.until!==Infinity)jobs.delete(url);}};
}
