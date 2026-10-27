import {esc} from './sports-identity.mjs';
import {timingContext,sweatView,sweatMarkup,createTimingReader} from './market-sweat.mjs';
const reader=createTimingReader(async url=>{
 const response=await fetch(url,{cache:'no-store',signal:AbortSignal.timeout(10000)});
 if(!response.ok)throw Error('Historical timing could not load.');
 return response.json();
});
const finite=value=>Number.isFinite(value)?value.toFixed(1):'—';
export function setupMarketSweat(root){
 const entries=new WeakMap();let rows=new Map(),dialog,opened=null,observer;
 const relevant=node=>node.isConnected&&Boolean(node.getClientRects().length);
 function paint(node,view){
  const entry=entries.get(node);if(!entry||!node.isConnected)return;
  entry.view=view;node.innerHTML=sweatMarkup(view);
  node.setAttribute('aria-label',`Sweat Score for ${entry.row.name}, ${entry.row.threshold}+ ${entry.row.metric}: ${view.score==null?view.label:Math.round(view.score)+' out of 100, historical hits '+view.hits+' of '+view.n}. Open timing details.`);
  if(opened===node.dataset.sweat)showDetails(node,false);
 }
 async function load(node,retry=false){
  const entry=entries.get(node);if(!entry||entry.loading||entry.view&&!retry)return;
  if(!entry.context){paint(node,{score:null,label:'No timing',reason:'Verified timing is currently available for points, rebounds, assists and threes with a verified player and game date.'});return;}
  if(retry){reader.invalidate(entry.context.url);entry.view=null;node.querySelector('b').textContent='…';}
  entry.loading=true;
  try{const data=await reader.read(entry.context.url,()=>relevant(node)&&entries.get(node)===entry);if(entries.get(node)===entry)paint(node,sweatView(data,entry.context,entry.row.threshold));}
  catch(error){if(error.name!=='AbortError'&&entries.get(node)===entry)paint(node,{score:null,label:'Retry timing',reason:'Historical timing could not load. Your prices and selections are unchanged.',retry:true});}
  finally{entry.loading=false;}
 }
 function showDetails(node,focus=true){
  const entry=entries.get(node);if(!entry)return;const {row,view,context}=entry;opened=node.dataset.sweat;
  if(!dialog){
   dialog=document.createElement('dialog');dialog.className='sweat-dialog';dialog.setAttribute('aria-labelledby','sweat-dialog-title');document.body.append(dialog);
   dialog.addEventListener('click',event=>{if(event.target.closest('[data-sweat-close]'))dialog.close();if(event.target.closest('[data-sweat-retry]')){const current=root.querySelector(`[data-sweat="${CSS.escape(opened)}"]`);if(current){void load(current,true);event.target.setAttribute('aria-busy','true');event.target.textContent='Loading…';}}});
   dialog.addEventListener('close',()=>{const current=root.querySelector(`[data-sweat="${CSS.escape(opened||'')}"]`);opened=null;current?.focus({preventScroll:true});});
  }
  const retainFocus=dialog.contains(document.activeElement);
  dialog.innerHTML=`<header><h2 id="sweat-dialog-title">Sweat Score</h2><button type="button" data-sweat-close aria-label="Close Sweat Score">×</button></header><p class="sweat-pick">${esc(row.name)} · ${row.threshold}+ ${esc(row.metric)}</p><p class="sweat-context">${esc(row.gameLabel||'Selected game')} · Historical sample${context?' before '+esc(context.cutoff):''}</p>${view?view.score!=null?`<div class="sweat-detail-score"><b>${Math.round(view.score)}<small> / 100</small></b><span>Higher = later completion among hits</span></div><dl><div><dt>Historical final hits</dt><dd>${view.hits}/${view.n} · ${(100*view.hits/view.n).toFixed(0)}%</dd></div><div><dt>Median finish · hits only</dt><dd>${finite(view.median)} game min</dd></div><div><dt>Hit before Q4 · all ${view.n}</dt><dd>${Number.isFinite(view.preQ4)?(100*view.preQ4).toFixed(0)+'%':'—'}</dd></div><div><dt>95% date-grouped interval</dt><dd>${view.interval.map(v=>v.toFixed(1)).join('–')}</dd></div></dl>`:`<p class="sweat-unavailable">${esc(view.reason)}</p>${view.n!=null?`<p>Verified sample: ${view.hits} hits in ${view.n} appearances.</p>`:''}${view.retry?'<button type="button" class="button-outline" data-sweat-retry>Retry timing</button>':''}`:'<p role="status">Loading verified timing…</p>'}<p class="sweat-method">Experimental historical measure: 100 × average completion time ÷ 48, among successful appearances only. Overtime counts as 100. Misses are excluded from Sweat, so read the hit count alongside it. This is not a predicted hit chance or betting-risk score.</p><p class="sweat-context">Up to 20 sampled verified earlier appearances; not necessarily consecutive or complete-season coverage. At least 10 appearances on 10 dates and 5 hits are required.</p>`;
  if(!dialog.open)dialog.showModal();if(focus||retainFocus)dialog.querySelector('[data-sweat-close]').focus();
 }
 root.addEventListener('click',event=>{const node=event.target.closest('[data-sweat]');if(node){showDetails(node);void load(node);}});
 if(typeof IntersectionObserver!=='undefined')observer=new IntersectionObserver(items=>{for(const item of items)if(item.isIntersecting){observer.unobserve(item.target);setTimeout(()=>{if(relevant(item.target))void load(item.target);},250);}},{threshold:0.01});
 return {sync(nextRows){
  rows=new Map(nextRows.map(row=>[String(row.id),row]));observer?.disconnect();
  for(const node of root.querySelectorAll('[data-sweat]')){
   const row=rows.get(node.dataset.sweat);if(!row)continue;
   const context=timingContext(row),prior=entries.get(node);
   if(!prior||prior.context?.url!==context?.url)entries.set(node,{row,context,view:null,loading:false});
   const entry=entries.get(node);if(entry.view)continue;
   if(observer)observer.observe(node);else if(relevant(node))setTimeout(()=>void load(node),250);
  }
  if(opened&&!root.querySelector(`[data-sweat="${CSS.escape(opened)}"]`))dialog?.close();
 }};
}
