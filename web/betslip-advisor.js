import {heatmapURL} from './milestone-heatmaps.mjs';
import {explorerURL} from './player-explorer.mjs';
import {pregameMarkup} from './pregame-intelligence.mjs';
import {contractKey,ticketIdentity} from './candidate-pool.mjs';
import {snapshotKey} from './betslip-advisor.mjs';
import {formatAmerican,legDecimal} from './points-math.mjs';
import {requestJSON,requestId as newRequestId} from './workflow-client.mjs';
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pct=v=>Number.isFinite(v)?(v*100).toFixed(1)+'%':'Unavailable';
const money=v=>Number.isFinite(v)?new Intl.NumberFormat('en-CA',{style:'currency',currency:'CAD'}).format(v):'Unavailable';
const pp=v=>Number.isFinite(v)?(v>=0?'+':'')+(v*100).toFixed(2)+' pp':'Unknown';
const name=l=>`${l.name||l.playerId} ${l.threshold}+ ${l.metric==='FG3M'?'3PM':l.metric}`;
const compactLeg=l=>Object.fromEntries(['id','book','gameId','playerId','metric','threshold','name','team','gameLabel','startsAt','american','decimal','checkedAt','updatedAt','priceStale','offerUnavailable','gameStatus'].filter(k=>l[k]!==undefined).map(k=>[k,l[k]]));
const proof=s=>!s?'No proof':s.provenOptimalWithinPool?'Proven optimal within this evaluated fixed-leg pool':s.completion==='exhausted'?'Search exhausted in this fixed-leg pool':'Best found before search limit';
async function api(path,data,signal){return requestJSON(path,{data:data??undefined,signal});}
const researchName=l=>`<a class="player-research-link" href="${esc(explorerURL(l))}">${esc(name(l))}</a><a class="heatmap-shortcut" href="${esc(heatmapURL(l))}" aria-label="Milestone heatmap for ${esc(name(l))}">▦</a>`;
export function setupBetslipAdvisor({getSlip,getMinHit=()=>70,apply,notify=()=>{},fetcher=api,root=document.getElementById('betslip-advisor')}){
 if(!root)return {sync(){}};
 root.innerHTML=`<button type="button" class="button-outline advisor-analyze" data-analyze>Analyze My Slip</button><p data-status role="status" aria-live="polite"></p><details class="advisor-preferences"><summary>Advisor preferences &amp; locks</summary><div class="advisor-fields"><label>Replacement hit floor · %<input data-pref="minHit" type="number" min="0" max="100" value="${getMinHit()}" step="1"></label><label>Material gain · joint pp<input data-pref="materialPP" type="number" min="0" max="100" value="1" step="0.1"></label><label>Hypothetical return target<input data-pref="returnGoal" type="number" min="0.01" max="10000000" step="0.01"></label><label>Rebuild leg count<input data-pref="legCount" type="number" min="1" max="8" step="1"></label><label>Available profit boost · %<input data-pref="boost" type="number" min="0" max="10000" step="0.1"></label></div><label class="advisor-check"><input data-boost-confirm type="checkbox"> I have this boost for this ticket</label><p>Only replacements use the hit floor. Locked originals may be below it. The material gain is your preference.</p><div data-locks></div><button type="button" class="text-button" data-unlock>Unlock all</button></details><div data-progress hidden><button type="button" class="text-button" data-cancel>Cancel analysis</button></div><div data-results></div>`;
 const $=q=>root.querySelector(q),prefs=()=>Object.fromEntries([...root.querySelectorAll('[data-pref]')].map(e=>[e.dataset.pref,Number(e.value)]));
 let initialized=false,preferencesEdited=false,locks=new Set(),result=null,job=null,requestId=null,analyzed=null,sourceKey='',busy=false,generation=0,controller=null,stale=false,lastSlipKey='';
 const originalSnapshot=()=>{const d=getSlip();return {slip:{legs:d.legs.map(compactLeg),quoted:d.quoted||'',quoteMeta:d.quoteMeta||null,quoteNeedsCheck:!!d.quoteNeedsCheck},settings:{stake:Number(d.stake),funding:d.funding||'cash',bonusStakeReturned:!!d.bonusStakeReturned,originalBoost:Number(d.boost||0),originalGoal:Number(d.returnGoal),originalLegGoal:Number(d.legGoal)}};};
 function request(mode='analyze'){
  const d=getSlip(),p=prefs();
  if(!d.legs?.length)throw new Error('Choose at least one milestone before analyzing your slip.');
  if(p.boost!==Number(d.boost||0)&&!$('[data-boost-confirm]').checked)throw new Error('Confirm that this profit boost is actually available for this ticket.');
  for(const e of root.querySelectorAll('[data-pref]'))if(!e.validity.valid||e.value==='')throw new Error('Enter valid advisor preferences.');
  return {requestId,slip:originalSnapshot().slip,settings:{stake:Number(d.stake),funding:d.funding||'cash',bonusStakeReturned:!!d.bonusStakeReturned,...p,locked:[...locks].sort(),mode}};
 }
 function invalidate(message='Slip or preferences changed. Analyze again before applying.'){
  if(!analyzed&&!busy)return;
  stale=true;generation++;controller?.abort();if(busy&&job)void fetcher('/api/parlay/advisor/cancel',{analysisId:job}).catch(()=>{});busy=false;$('[data-progress]').hidden=true;
  $('[data-status]').textContent=message;for(const b of root.querySelectorAll('[data-apply]'))b.disabled=true;$('[data-analyze]').disabled=false;
 }
 function sync(){
  const d=getSlip(),ids=new Set(d.legs.map(contractKey));locks=new Set([...locks].filter(k=>ids.has(k)));
  if(!initialized||!preferencesEdited){$('[data-pref="returnGoal"]').value=d.returnGoal||200;$('[data-pref="legCount"]').value=d.legs.length||d.legGoal||6;$('[data-pref="boost"]').value=d.boost||0;initialized=true;}
  const k=snapshotKey(originalSnapshot());if(lastSlipKey&&lastSlipKey!==k)invalidate();lastSlipKey=k;
  $('[data-analyze]').disabled=busy;
  const lockKey=d.legs.map(contractKey).join('|');if($('[data-locks]').dataset.key!==lockKey){
   $('[data-locks]').dataset.key=lockKey;$('[data-locks]').innerHTML=d.legs.map(l=>`<label class="advisor-lock"><input type="checkbox" data-lock="${esc(contractKey(l))}" ${locks.has(contractKey(l))?'checked':''}><span>${researchName(l)}</span><small>Lock</small></label>`).join('');
  }
 }
 const metrics=t=>`<dl class="advisor-metrics"><div><dt>Independence estimate</dt><dd>${pct(t.probability)}</dd></div><div><dt>Hypothetical return</dt><dd>${money(t.hypotheticalReturn)}</dd></div><div><dt>Weakest estimate</dt><dd>${pct(t.weakest)}</dd></div><div><dt>Below preference</dt><dd>${t.belowFloor}</dd></div></dl>`;
 function renderProposal(p){
  const t=p.ticket,quote=t.actualPricing?.valid?`Separate exact quote: ${money(t.actualPricing.returned)}`:'Actual payout unknown · new exact-ticket quote required';
  return `<article class="advisor-proposal"><b>${p.kind==='one-leg'?'One-leg change':p.kind==='two-leg'?'Two-leg improvement':p.kind==='unlocked'?'Improve unlocked legs':'Full rebuild'}</b><small>${p.changed} substitution${p.changed===1?'':'s'} · ${p.material?'Meets preferred material gain':'Smaller estimated gain'}</small><div class="advisor-changes">${p.removed.map(l=>`<div class="advisor-old">− ${researchName(l)}</div>`).join('')}${p.added.map(l=>`<div>+ ${researchName(l)} <b>${esc(formatAmerican(l.american))}</b></div>`).join('')}</div><table class="advisor-comparison"><caption>Current vs proposed · hypothetical prices</caption><thead><tr><th scope="col">Measure</th><th scope="col">Current</th><th scope="col">Proposed</th></tr></thead><tbody><tr><th scope="row">Est. hit</th><td>${pct(result.original.probability)}</td><td>${pct(t.probability)}</td></tr><tr><th scope="row">Hyp. return</th><td>${money(result.original.hypotheticalReturn)}</td><td>${money(t.hypotheticalReturn)}</td></tr><tr><th scope="row">Weakest</th><td>${pct(result.original.weakest)}</td><td>${pct(t.weakest)}</td></tr></tbody></table><p><b>${pp(p.deltaProbability)}</b> estimated hit · ${money(p.deltaReturn)} hypothetical payout change · ${pp(p.deltaWeakest)} weakest change</p><small>${esc(quote)}</small><details><summary>Comparison details</summary><p>${p.ticket.legCount} legs · ${p.deltaEvidence>=0?'+':''}${p.deltaEvidence} supported legs. Compatibility ${esc(result.original.compatibility.status)} → ${esc(t.compatibility.status)}.</p><p>${esc(proof(p.search))}. Coverage ${result.coverageComplete?'complete':'incomplete'}; hypothetical pricing only.</p>${t.legs.map(l=>`<p>${researchName(l)} · ${pct(l.recommendation?.estimatedHit/100)}</p>`).join('')}${t.compatibility.flags.map(f=>`<p>${esc(f.explanation)}</p>`).join('')}</details><div class="advisor-actions"><button type="button" class="button-primary" data-apply="${esc(p.id)}" ${stale?'disabled':''}>Apply This Change</button><button type="button" class="text-button" data-reject="${esc(p.id)}">Dismiss</button></div></article>`;
 }
 function render(){
  const r=result,o=r.original;
  $('[data-status]').textContent=r.message;
  const details=r.assessment.map(a=>{const m=a.leg.recommendation||{},hist=x=>x?.n?`${x.hits}/${x.n} (${Number(x.pct).toFixed(1)}%)`:'Unavailable';return `<details class="advisor-leg"><summary><span>${esc(name(a.leg))}<small>${esc(a.leg.team)} · ${esc(a.label)}</small></span><b>${pct(a.probability)}</b></summary>${pregameMarkup(a.leg)}<p>${esc(formatAmerican(a.leg.american))} · break-even ${pct(a.breakEven)} · edge ${Number.isFinite(a.edgePP)?a.edgePP.toFixed(1)+' pp':'unknown'}</p><p>Marginal ${a.interval?a.interval.level+'% interval '+pct(a.interval.lower)+'–'+pct(a.interval.upper):'uncertainty unavailable'} · ${esc(a.evidenceStrength)} evidence · ${esc(a.evidence.reason)}</p><p>${esc(a.history.currentSeason)} ${hist(a.history.current)} · weight ${a.history.currentWeight??'—'}%<br>${esc(a.history.priorSeason)} ${hist(a.history.prior)} · weight ${a.history.priorWeight??'—'}%</p><p>${esc(a.freshness)} · ${esc(a.priceAt||'No price timestamp')}</p>${(m.flags||[]).map(f=>`<p>${esc(f)}</p>`).join('')}${a.compatibilityWarnings.map(f=>`<p>${esc(f.explanation)}</p>`).join('')}${a.removal?`<p>Without this leg: ${pct(a.removal.probability)} estimated hit (${pp(a.removal.probabilityChange)}); ${money(a.removal.hypotheticalReturn)} hypothetical return (${money(a.removal.hypotheticalPayoutChange)}). Individual hypothetical multiplier ${legDecimal(a.leg).toFixed(3)}.</p><p>${a.removal.actualQuotedPayoutChange===null?'Actual payout change unknown':money(a.removal.actualQuotedPayoutChange)+' observed exact-quote payout change'}. ${esc(a.removal.explanation)}</p>`:''}</details>`;}).join('');
  $('[data-results]').innerHTML=`<h4>Your SGP <small>${o.legCount} legs · ${esc(r.scope.book)}</small></h4>${metrics(o)}<p>${o.targetMet?'Meets':'Below'} hypothetical target. ${o.actualPricing.valid?`Actual quoted return ${money(o.actualPricing.returned)} · model-implied expected profit ${money(o.actualPricing.expectedProfit)}`:`Actual exact quote unavailable: ${esc(o.actualPricing.reason)}`}</p><details><summary>Pricing &amp; model limitations</summary><p>Hypothetical decimal product ${o.decimal?.toFixed(4)||'unknown'}. Hypothetical expected profit ${money(o.hypotheticalExpectedProfit)}; this does not establish positive betting value.</p>${r.warnings.map(w=>`<p>${esc(w)}</p>`).join('')}${o.compatibility.flags.map(f=>`<p>${esc(f.explanation)}</p>`).join('')}</details><h4>Leg assessments</h4>${details}<details class="advisor-coverage"><summary>Market coverage · ${r.coverageComplete?'4/4 categories verified':'incomplete'}</summary>${r.coverage.map(c=>`<p>${esc(c.metric)} · ${esc(c.status)} · ${esc(c.pricesAt||c.error||'No verified timestamp')}</p>`).join('')}<p>${r.eligibleReplacements} eligible replacements.</p></details>${r.readOnly?'':`<h4>Recommended Changes</h4><div data-proposals>${r.proposals.map(renderProposal).join('')||'<p>No material improvement found under the current constraints.</p>'}</div>${r.smallerImprovements.length?`<details><summary>Smaller estimated improvements</summary>${r.smallerImprovements.map(renderProposal).join('')}</details>`:''}<details><summary>Feasibility &amp; alternate constraints</summary><p>${r.feasibility.eligibleReplacements} eligible replacements. Highest estimated hit found under target: ${pct(r.feasibility.highestProbabilityFoundUnderPayout)}. Highest hypothetical payout found with the replacement floor: ${money(r.feasibility.highestHypotheticalPayoutFoundUnderFloor)}.</p><p>Payout upper bound ignoring compatibility: ${money(r.feasibility.payoutUpperBoundIgnoringCompatibility)}. ${r.feasibility.payoutMaximumProven?'Maximum proven in loaded contracts.':'Payout maximum not proven.'} Joint feasibility: ${r.feasibility.jointlyFeasible===true?'a feasible ticket was found':r.feasibility.jointlyFeasible===false?'infeasible in the verified pool':'not established'}.</p><p>${esc(r.feasibility.scope)}. ${esc(r.feasibility.note)}</p><p>Explore a lower target or replacement floor in Advisor preferences. To change leg count, explicitly use Rebuild entire ticket. A different boost requires an available offer; stake stays fixed.</p></details><div class="advisor-actions"><button type="button" class="button-outline" data-mode="unlocked">Improve unlocked legs</button><button type="button" class="text-button" data-nochange>Keep my slip</button></div><details class="advisor-rebuild"><summary>Full Rebuild</summary><p>Search the available game market for the selected leg count. Your locks remain fixed. Unlock explicitly to replace everything.</p><button type="button" class="button-outline" data-mode="rebuild">Rebuild entire ticket</button></details>`}`;
 }
 async function analyze(mode='analyze'){
  if(busy){$('[data-status]').textContent='Analysis is already running. You can cancel below.';return;}
  let snap;try{requestId=newRequestId();snap=request(mode);}catch(e){$('[data-status]').textContent=e.message;return;}
  const deadline=performance.now()+45000;
  const turn=++generation;job=requestId;controller=new AbortController();busy=true;stale=false;analyzed=snap;sourceKey=snapshotKey(originalSnapshot());$('[data-results]').innerHTML='';$('[data-progress]').hidden=false;$('[data-analyze]').disabled=true;$('[data-status]').textContent='Checking available prices and forecasts for this game and sportsbook…';
  try{
   let j=await fetcher('/api/parlay/advisor',snap,controller.signal);job=j.id;
   if(turn!==generation){void fetcher('/api/parlay/advisor/cancel',{analysisId:job}).catch(()=>{});return;}
   while(j.status==='loading'){
    if(performance.now()>deadline){void fetcher('/api/parlay/advisor/cancel',{analysisId:job}).catch(()=>{});throw new Error('Advisor analysis timed out after 45 seconds. Your slip is unchanged.');}
    $('[data-status]').textContent=j.phase+(j.progress?` · ${j.progress.completed}/${j.progress.total} markets`:'');
    await new Promise(resolve=>setTimeout(resolve,500));if(turn!==generation)return;
    j=await fetcher('/api/parlay/advisor/jobs/'+job,null,controller.signal);
   }
   if(turn!==generation)return;
   if(j.status!=='ready')throw new Error(j.error||'Analysis cancelled');
   if(sourceKey!==snapshotKey(originalSnapshot())||snapshotKey(snap)!==snapshotKey(request(mode))){invalidate();return;}
   result=j.result;render();
  }catch(e){if(turn===generation&&e.name!=='AbortError')$('[data-status]').textContent=e.message;}
  finally{if(turn===generation){busy=false;$('[data-progress]').hidden=true;$('[data-analyze]').disabled=false;}}
 }
 root.addEventListener('input',e=>{if(e.target.matches('[data-pref],[data-boost-confirm]')){preferencesEdited=true;invalidate('Advisor preferences changed. Analyze again to explore this scenario.');}});
 root.addEventListener('change',e=>{if(e.target.matches('[data-lock]')){e.target.checked?locks.add(e.target.dataset.lock):locks.delete(e.target.dataset.lock);invalidate('Locks changed. Analyze again.');}});
 root.addEventListener('click',async e=>{
  const b=e.target.closest('button');if(!b||b.disabled)return;
  if(b.hasAttribute('data-analyze'))return void analyze();
  if(b.dataset.mode)return void analyze(b.dataset.mode);
  if(b.hasAttribute('data-unlock')){locks.clear();for(const c of root.querySelectorAll('[data-lock]'))c.checked=false;invalidate('Locks cleared. Analyze again.');return;}
  if(b.hasAttribute('data-cancel')){invalidate('Analysis cancelled. Your slip is unchanged.');return;}
  if(b.hasAttribute('data-nochange')){await fetcher('/api/parlay/advisor/feedback',{analysisId:job,action:'no-change'}).catch(()=>{});$('[data-status]').textContent='Kept your original slip.';return;}
  if(b.dataset.reject){await fetcher('/api/parlay/advisor/feedback',{analysisId:job,proposalId:b.dataset.reject,action:'rejected'}).catch(()=>{});b.closest('.advisor-proposal').remove();return;}
  if(b.dataset.apply){
   if(stale||sourceKey!==snapshotKey(originalSnapshot())||snapshotKey(analyzed)!==snapshotKey(request(analyzed.settings.mode))){invalidate();return;}
   b.disabled=true;const turn=generation,id=job;
   try{
    const v=await fetcher('/api/parlay/advisor/verify',{analysisId:id,proposalId:b.dataset.apply,snapshot:request(analyzed.settings.mode)});
    if(turn!==generation||sourceKey!==snapshotKey(originalSnapshot())||snapshotKey(analyzed)!==snapshotKey(request(analyzed.settings.mode))){invalidate();return;}
    // This click is the sole mutation boundary. The quote is never transferred.
    apply(v.legs,v.settings);
    await fetcher('/api/parlay/advisor/feedback',{analysisId:id,proposalId:b.dataset.apply,action:'accepted'}).catch(()=>notify('Change applied; advisor feedback could not be saved.'));
    invalidate('Change applied. Exact quote cleared; obtain a new sportsbook quote.');notify('Advisor change applied. Review the new exact sportsbook quote.');
   }catch(error){invalidate(error.message);}
  }
 });
 sync();return {sync,analyze,invalidate};
}
