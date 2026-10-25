import {contractKey,ticketIdentity,eligibleCandidate} from './candidate-pool.mjs';
import {legDecimal,formatAmerican} from './points-math.mjs';

const $=id=>document.getElementById(id);
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money=v=>new Intl.NumberFormat('en-CA',{style:'currency',currency:'CAD'}).format(v);
const pct=v=>(100*v).toFixed(1)+'%';
export function coverageText(pool){
 return `${pool.ready}/${pool.total} markets loaded${pool.complete?' · complete':' · incomplete'}${pool.unknown?' · '+pool.unknown+' not loaded':''}${pool.loading?' · '+pool.loading+' loading':''}${pool.failed?' · '+pool.failed+' unavailable':''}${pool.empty?' · '+pool.empty+' with no offers':''}`;
}

export function setupParlayLab(config){
 let results=null,worker=null,signature='',book='',preferences={},busy=false;
 const form=$('parlay-lab-form'),fields=['stake','return','legs','hit','boost','pool'];
 try{const saved=JSON.parse(localStorage.getItem('courtside-parlay-lab-v1')||'{}');if(saved&&typeof saved==='object'&&!Array.isArray(saved))preferences=saved;}catch{}
 const settings=()=>({book:config.getState().book,stake:Number($('lab-stake').value),returnGoal:Number($('lab-return').value),legCount:Number($('lab-legs').value),
  minHit:Number($('lab-hit').value),boost:Number($('lab-boost').value),poolLimit:Number($('lab-pool').value),minDecimal:config.getMinDecimal(),
  lockedLegs:$('lab-lock').checked?config.getSlip().legs:[]});
 const save=()=>{
  preferences[book]=Object.fromEntries(fields.map(field=>[field,$('lab-'+field).value]));preferences[book].lock=$('lab-lock').checked;
  try{localStorage.setItem('courtside-parlay-lab-v1',JSON.stringify(preferences));}catch{}
 };
 const fingerprint=pool=>JSON.stringify({book,season:config.getState().season,type:config.getState().type,coverage:pool.coverage,
  candidates:pool.candidates.map(row=>[contractKey(row),row.recommendation.estimatedHit,row.recommendation.lower,legDecimal(row),row.checkedAt,row.recommendation.evidence,row.recommendation.version]),
  settings:settings(),quotedTicket:config.getSlip().quoted.trim()?ticketIdentity(config.getSlip().legs):null,quote:config.getSlip().quoted,quoteNeedsCheck:config.getSlip().quoteNeedsCheck});
 const invalidate=message=>{
  const wasBusy=busy;
  if(worker){worker.terminate();worker=null;busy=false;$('lab-generate').disabled=false;}
  if(results||wasBusy){results=null;$('lab-results').innerHTML='';$('lab-result-status').textContent=message;}
 };
 function sync(){
  const state=config.getState();
  if(state.book!==book){
   book=state.book;
   const saved=preferences[book]||{},slip=config.getSlip();
   const defaults={stake:slip.stake,return:slip.returnGoal,legs:slip.legGoal,hit:70,boost:slip.boost,pool:80};
   for(const field of fields)$('lab-'+field).value=saved[field]??defaults[field];
   $('lab-lock').checked=saved.lock??false;
  }
  $('lab-book').value=book;
  const pool=config.getPool();
  $('lab-coverage').textContent=coverageText(pool)+` · ${pool.candidates.length} fresh pregame milestones before Lab filters · PTS / REB / AST / 3PM`;
  $('lab-price-filter').textContent='Uses suggestion odds filter: '+config.getPriceLabel()+'. Positive individual estimated edge required.';
  const next=fingerprint(pool);
  if(signature&&next!==signature)invalidate('Data, settings or the slip changed. Generate again to compare current tickets.');
  signature=next;
 }
 function render(result,pool){
  const {search,objectives}=result;
  $('lab-result-status').textContent=(result.status==='goal-found'?'Return goal reached by a combination found in this search.':result.status==='goal-not-found'?`No ticket found meeting the goal. Closest found is ${money(result.closest.shortfall)} short.`:'Not enough compatible eligible milestones for the exact leg count.')+
   ` ${search.evaluatedTickets.toLocaleString()} complete ${search.evaluatedTickets===1?'ticket':'tickets'} compared; ${search.consideredCandidates} candidates + ${search.locked} locks. `+
   (search.approximate?'Bounded search; global best or infeasibility is not guaranteed. ':'All combinations within this filtered pool were considered. ')+
   (!pool.complete?'Scan incomplete; unloaded markets remain unknown. ':'');
  $('lab-results').innerHTML=result.alternatives.map((ticket,index)=>{
   const labels=[];
   const checked=new Date(ticket.freshness.oldestCheckedAt).toLocaleTimeString('en-CA',{hour:'numeric',minute:'2-digit',timeZone:'America/Toronto'});
   const dependencies=(new Set(ticket.legs.map(l=>l.gameId)).size<ticket.legs.length?'Same-game correlation unmodeled. ':'')+(new Set(ticket.legs.map(l=>String(l.playerId||l.name))).size<ticket.legs.length?'Same-player dependency unmodeled. ':'');
   if(objectives.hitProbability[0]?.id===ticket.id)labels.push('Highest hit chance · goal met');
   if(objectives.hypotheticalExpectedProfit[0]?.id===ticket.id)labels.push('Highest hypothetical expected profit');
   if(objectives.conservative[0]?.id===ticket.id)labels.push('Conservative heuristic · goal met');
   if(!labels.length)labels.push(ticket.targetMet?'Goal-meeting alternative':'Below-goal alternative');
   return `<article class="lab-ticket"><div class="lab-ticket-heading"><h4>Combination ${index+1}</h4><span class="lab-goal ${ticket.targetMet?'is-met':''}">${ticket.targetMet?'Goal met':money(ticket.shortfall)+' short'}</span></div><p class="lab-objective">${labels.map(esc).join(' · ')}</p><ul class="lab-legs">${ticket.legs.map((leg,i)=>`<li><div><strong>${esc(leg.name)} <b>${leg.threshold}+ ${leg.metric==='FG3M'?'3PM':esc(leg.metric)}</b></strong><small>${esc(leg.gameLabel)} · ${esc(leg.recommendation.evidence||'Unspecified')} evidence · lower ${pct(leg.recommendation.lower/100)}</small></div><span>${esc(formatAmerican(leg.american))}<small>${pct(ticket.individualProbabilities[i])} est. hit</small></span></li>`).join('')}</ul><dl class="lab-ticket-metrics"><div><dt>Independent hit estimate</dt><dd>${pct(ticket.independentProbability)}</dd></div><div><dt>${ticket.payoutSource==='quote'?'Quoted':'Hypothetical'} total return</dt><dd>${money(ticket.totalReturn)}</dd></div><div><dt>${ticket.payoutSource==='quote'?'Quote-based':'Hypothetical'} expected profit</dt><dd>${money(ticket.expectedProfit)}</dd></div><div><dt>Lower-bound product · heuristic</dt><dd>${pct(ticket.conservativeJointHeuristic)}</dd></div></dl><p class="lab-correlation">${esc(dependencies)}Joint estimate unvalidated.</p><p class="lab-freshness">Fresh pregame · oldest check ${esc(checked)} ET</p><p class="lab-basis">${ticket.combinedDecimal.toFixed(4)}× individual-price product · ${result.goal.boost}% profit boost · ${money(result.goal.stake)} stake.${ticket.payoutSource==='quote'?` Exact-ticket quote ${ticket.quotedDecimal.toFixed(4)}× used; multiplied-price return would be ${money(ticket.hypotheticalReturn)} with hypothetical expected profit ${money(ticket.hypotheticalExpectedProfit)}.`:''} Expected profit = joint estimate × total return − stake. Positive EV is not established.</p><details class="lab-assumptions"><summary>Assumptions, correlation &amp; freshness</summary><p>${ticket.warnings.map(esc).join(' ')}</p><p>${ticket.joint.assumptions.map(esc).join(' ')} Model: ${esc(ticket.joint.modelId)} · ${esc(ticket.joint.validationStatus)}. Lower-bound product is a ranking heuristic, not a joint probability interval.</p><p>Fresh pregame prices at generation. Oldest price check ${esc(new Date(ticket.freshness.oldestCheckedAt).toLocaleTimeString('en-CA',{hour:'numeric',minute:'2-digit',timeZone:'America/Toronto'}))} ET. Rechecked before copying.</p></details><button type="button" class="button-outline" data-lab-copy="${index}">Copy ${ticket.legs.length} legs to slip</button></article>`;
  }).join('');
  $('lab-results').querySelectorAll('[data-lab-copy]').forEach(button=>button.addEventListener('click',()=>{
   if(!results)return;
   try{
    const ticket=results.alternatives[Number(button.dataset.labCopy)],current=config.getPool(),byId=new Map(current.candidates.map(row=>[contractKey(row),row])),params=settings();
    const selected=ticket.legs.map(leg=>byId.get(contractKey(leg)));
    if(selected.some((leg,i)=>!leg||!eligibleCandidate(leg,{...params,now:Date.now()})||legDecimal(leg)!==legDecimal(ticket.legs[i])||leg.recommendation.estimatedHit!==ticket.legs[i].recommendation.estimatedHit))throw new Error('A price or estimate changed, or a game started. Generate again before copying.');
    config.copyToSlip(selected,params);sync();
   }catch(error){invalidate(error.message);$('lab-result-status').textContent=error.message;config.notify(error.message);}
  }));
 }
 async function generate(event){
  event.preventDefault();if(busy)return;
  if(!form.reportValidity())return;
  sync();save();invalidate('');
  const pool=config.getPool(),params=settings(),slip=config.getSlip();
  if(params.lockedLegs.some(l=>!pool.candidates.some(row=>contractKey(row)===contractKey(l)))){
   $('lab-result-status').textContent='A locked selection has no fresh eligible estimate in the loaded four-stat pool. Scan its market or unlock the slip.';return;
  }
  busy=true;$('lab-generate').disabled=true;$('lab-result-status').textContent='Comparing complete combinations…';
  const sourceSignature=signature;
  // Failure of research collection never prevents live comparison.
  const research=config.beginResearch?config.beginResearch().catch(error=>({error:error.message})):null;

  const url=new URL('./parlay-worker.mjs',import.meta.url);url.search=new URL(import.meta.url).search;
  try{worker=new Worker(url,{type:'module'});}catch{busy=false;$('lab-generate').disabled=false;$('lab-result-status').textContent='The comparison worker is unavailable in this browser.';return;}
  worker.onmessage=event=>{
   worker?.terminate();worker=null;busy=false;$('lab-generate').disabled=false;
   sync();if(signature!==sourceSignature)return;
   if(event.data.error){$('lab-result-status').textContent=event.data.error;return;}
   results=event.data.result;render(results,pool);
   if(config.archiveResearch)void config.archiveResearch({result:results,pool,params,research});
  };
  worker.onerror=()=>{worker?.terminate();worker=null;busy=false;$('lab-generate').disabled=false;$('lab-result-status').textContent='The comparison worker could not run. Reload and try again.';};
  worker.postMessage({...params,researchSampleLimit:config.researchSampleLimit?.()??0,candidates:pool.candidates,now:Date.now(),actualQuote:slip.quoted.trim()&&!slip.quoteNeedsCheck?{american:slip.quoted,legs:slip.legs}:null});
 }
 form.addEventListener('submit',generate);
 form.addEventListener('input',event=>{if(event.target.id==='lab-book')return;save();sync();});
 $('lab-book').addEventListener('change',()=>config.onBook($('lab-book').value));
 $('lab-scan').addEventListener('click',async()=>{
  $('lab-scan').disabled=true;
  try{await config.scanAll();sync();}finally{$('lab-scan').disabled=false;}
 });
 $('parlay-lab').addEventListener('toggle',()=>{if($('parlay-lab').open)sync();});
 sync();return {sync};
}
