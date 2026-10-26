import {mountTicketComfort} from './milestone-timing.js';
import {esc,setIdentityHTML} from './sports-identity.mjs';
import {position,checkpoints,summaryHTML,renderFrame} from './courtside-replay.mjs';
const $=id=>document.getElementById(id);
let report=null,index=0,version=0,timer=null,controller=null,followFinal=true;
function navigate(next){index=position(next,report.frames.length);followFinal=index===report.frames.length-1;render();}
function render(){
 if(!report)return;
 const f=report.frames[index];$('cr-lab').hidden=false;
 $('cr-position').textContent=f.label;$('cr-count').textContent=`${f.hit} / ${f.total} achieved`;
 $('cr-range').max=String(report.frames.length-1);$('cr-range').value=String(index);$('cr-range').setAttribute('aria-valuetext',`${f.label}, ${f.hit} of ${f.total} milestones achieved`);
 $('cr-prev').disabled=index===0;$('cr-next').disabled=index===report.frames.length-1;
 $('cr-periods').innerHTML=checkpoints(report).map(p=>`<button data-jump="${p.index}" aria-pressed="${p.index===index}">${esc(p.label)}</button>`).join('');
 $('cr-important').innerHTML=report.important.map(p=>`<button data-jump="${p.index}">${esc(p.label)} · ${esc(p.at)}</button>`).join('');
 $('cr-event').textContent=f.kind==='final'?'Final NBA grading, including overtime.':f.description||'Verified period checkpoint; exact achievement clock unavailable.';
 setIdentityHTML($('cr-summary'),summaryHTML(report));setIdentityHTML($('cr-progress'),renderFrame(report,index));
 const final=report.frames.at(-1);
 $('cr-achievements').innerHTML=report.achievements.map((a,i)=>{const l=final.legs[i];return `<div class="cr-achievement"><span><b>${esc(l.name)}</b><small>${esc(l.threshold)}+ ${esc(l.metric==='FG3M'?'3PM':l.metric)} · ${l.status==='hit'?'NBA hit':l.status==='miss'?'Final miss':'Under review'}</small>${a.laterRevised?'<small class="cr-note">Achievement later revised</small>':''}</span>${a.index!=null?`<button data-jump="${a.index}">${report.mode==='period-only'?'By ':''}${esc(a.at)}</button>`:'<small>Timing unavailable</small>'}</div>`;}).join('');
 $('cr-evidence').innerHTML=`<p><b>Coverage:</b> ${esc(report.mode)}. ${report.mode==='play-by-play'?'Game clocks come from NBA events. Assist credits require a unique same-team player identity and final-total reconciliation.':report.mode==='period-only'?'Milestones were reached by the displayed period end; exact clocks are unknown.':'Only the official final is supported; no earlier values or achievement times are inferred.'}</p><p>NBA final outcome: ${esc(report.nbaOutcome)}. ${report.ticket.cashConfirmed?'Bookmaker cash settlement separately recorded.':'Bookmaker cash settlement unconfirmed.'}</p><p>Archived NBA data: ${esc(report.sourceAt||'Unavailable')}<br>Final grading source: ${esc(report.finalSourceAt||'Unavailable')}</p>${report.issues.map(x=>`<p class="cr-note">${esc(x)}</p>`).join('')}${report.corrections.length?`<p>${report.corrections.length} live/final corrections were retained by the tracker. They are observation times, not historical event clocks.</p>`:''}<details><summary>Original recorded selections &amp; prices</summary>${(report.ticket.originalLegs||[]).map(l=>`<p>${esc(l.name)} · ${esc(l.threshold)}+ ${esc(l.metric)} · ${l.american==null?'Individual odds not recorded':esc((l.american>0?'+':'')+l.american)}</p>`).join('')}<p>Base ticket decimal: ${esc(report.ticket.baseDecimal??'Not recorded')} · price source: ${esc(report.ticket.priceSource??'Not recorded')}</p></details><p>${esc(report.eventHistory)}</p><p>Raw evidence SHA-256: <code>${esc(report.sourceHash||'No historical evidence archived')}</code></p>`;
 $('cr-status').textContent=report.loading?'Retrieving NBA history in the background. Final results are already available.':report.collectionError?report.collectionError:report.mode==='final-only'?'Final-only coverage. Earlier progress is unavailable; no event times have been invented.':`Retrospective ${report.mode==='play-by-play'?'event replay':'period checkpoints'} · move through the game or jump to a milestone.`;
}
async function load(id){
 clearTimeout(timer);controller?.abort();const v=++version;controller=new AbortController();const timeout=setTimeout(()=>controller?.abort(),10000);
 try{
  const response=await fetch('/api/game-replay?ticket='+encodeURIComponent(id),{signal:controller.signal,cache:'no-store'}),data=await response.json();
  if(v!==version)return;if(!response.ok)throw Error(data.error||'Replay unavailable.');
  if(!Array.isArray(data.frames)||!data.frames.length)throw Error('Replay evidence is unavailable.');
  report=data;mountTicketComfort($('cr-achievements'),id);index=followFinal?data.frames.length-1:position(index,data.frames.length);render();
  if(data.loading&&!document.hidden)timer=setTimeout(()=>load(id),3000);
 }catch(error){if(v===version)$('cr-status').textContent=error.name==='AbortError'?'Replay request timed out. Use Refresh saved replay to retry.':error.message;}
 finally{clearTimeout(timeout);}
}
$('cr-range').addEventListener('input',e=>navigate(e.target.value));$('cr-prev').addEventListener('click',()=>navigate(index-1));$('cr-next').addEventListener('click',()=>navigate(index+1));
document.addEventListener('click',e=>{const b=e.target.closest('[data-jump]');if(b&&report)navigate(b.dataset.jump);});
$('cr-ticket').addEventListener('change',()=>{report=null;index=0;followFinal=true;$('cr-lab').hidden=true;$('cr-summary').replaceChildren();const u=new URL(location.href);u.searchParams.set('ticket',$('cr-ticket').value);history.replaceState(null,'',u);void load($('cr-ticket').value);});
document.addEventListener('visibilitychange',()=>{clearTimeout(timer);if(document.hidden)controller?.abort();else if(report?.loading)void load($('cr-ticket').value);});
async function start(){if($('cr-refresh').disabled)return;$('cr-refresh').disabled=true;try{const r=await fetch('/api/game-replay',{cache:'no-store',signal:AbortSignal.timeout(10000)}),d=await r.json();if(!r.ok)throw Error(d.error||'Replay unavailable.');const rows=d.tickets||[];$('cr-empty').hidden=rows.length>0;$('cr-ticket').replaceChildren(...rows.map(t=>new Option(`${t.label} · ${t.book==='fanduel'?'FanDuel':t.book} · ${t.legs} legs · ${String(t.date).slice(0,10)}`,t.id)));if(!rows.length){report=null;$('cr-lab').hidden=true;$('cr-summary').replaceChildren();$('cr-status').textContent='No supported completed games.';return;}const wanted=new URL(location.href).searchParams.get('ticket');$('cr-ticket').value=rows.some(t=>t.id===wanted)?wanted:rows[0].id;await load($('cr-ticket').value);}catch(e){$('cr-status').textContent=e.message+(report?' · Previous saved replay retained.':'');}finally{$('cr-refresh').disabled=false;}}
$('cr-refresh').addEventListener('click',()=>void start());
void start();
