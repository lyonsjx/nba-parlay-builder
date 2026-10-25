import {renderBriefing,previousSlate} from './daily-briefing.mjs';
const root=document.getElementById('daily-briefing');
if(root){
 const status=root.querySelector('[data-db-status]'),content=root.querySelector('[data-db-content]'),select=root.querySelector('[data-db-date]');let index=null,pending=false,current=null,chosen='';
 async function get(path){const r=await fetch(path,{cache:'no-store'});if(!r.ok)throw Error('Briefing not yet available');return r.json();}
 async function show(){
  const item=index?.days.find(d=>d.date===chosen)||index?.days[0];if(!item)return;
  if(current===item.url)return;
  const b=await get(item.url);content.innerHTML=renderBriefing(b);current=item.url;
 }
 async function refresh(){
  if(pending)return;pending=true;
  try{
   const [i,s]=await Promise.allSettled([get('/daily-briefing-data/index.json'),get('/daily-briefing-data/status.json')]);
   const saved=s.status==='fulfilled'?s.value:null;
   if(i.status==='fulfilled'){
    index=i.value;const previous=chosen;select.replaceChildren(...index.days.map(d=>{const op=document.createElement('option');op.value=d.date;op.textContent=d.date;return op;}));
    chosen=index.days.some(d=>d.date===previous)?previous:index.days[0]?.date||'';select.value=chosen;select.hidden=!index.days.length;await show();
   }
   status.textContent=saved?.status==='waiting'?`${saved.targetDate}: ${saved.reason} This updates automatically.`:saved?.status==='unavailable'?saved.reason:index?.days.length?'Generated automatically from saved evidence. Cash and NBA results are separate.':'The daily briefing will appear after final results are available. No manual refresh is needed.';
   if(index?.days[0]?.date<previousSlate())status.textContent+=` Latest saved slate: ${index.days[0].date}; ${previousSlate()} is not ready yet.`;
   status.classList.toggle('db-warning',saved?.status==='unavailable'||saved?.status==='waiting');
  }catch{status.textContent='The saved briefing could not be read. Existing results stay available; this will retry automatically.';}finally{pending=false;}
 }
 select.addEventListener('change',async()=>{chosen=select.value;try{await show();}catch{status.textContent='That saved version is temporarily unavailable. It has not been replaced with another date.';}});
 refresh();setInterval(()=>{if(document.visibilityState==='visible')refresh();},60000);
}
