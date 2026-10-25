import {ticketIdentity} from './candidate-pool.mjs';
import {legDecimal,formatAmerican,americanOdds,parlayPrice,applyProfitBoost} from './points-math.mjs';
import {cashWinnings,MOONSHOT_PRESET} from './ticket-funding.mjs';
import {interactiveEvidence,MIN_EFFECTIVE_GAMES} from './interactive-evidence.mjs';
const $=id=>document.getElementById(id),esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money=v=>new Intl.NumberFormat('en-CA',{style:'currency',currency:'CAD'}).format(v),pct=v=>(100*v).toFixed(1)+'%';
export function coverageText(pool){return `${pool.ready}/${pool.total} markets loaded${pool.complete?' · complete':' · incomplete'}${pool.unknown?' · '+pool.unknown+' not loaded':''}${pool.loading?' · '+pool.loading+' loading':''}${pool.failed?' · '+pool.failed+' unavailable':''}${pool.empty?' · '+pool.empty+' with no offers':''}`;}
async function api(path,data){const response=await fetch(path,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});const payload=await response.json();if(!response.ok)throw new Error(payload.error||'Interactive request failed');return payload;}
const messages={
 'market-changed':'A selected game started, moved or its price aged during the search. Generate again using the current slate.',
 'no-offers':'No valid pregame sportsbook offers are available in the verified markets.',
 'no-eligible-candidates':'No contracts passed your eligibility filters. Open diagnostics to see which filters limit the pool.',
 'insufficient-candidates':'Too few eligible milestones for the exact leg count.',
 'insufficient-compatible-groups':'Too few compatible player/statistic groups; multiple thresholds for one player/stat count as one group.',
 'insufficient-same-game-groups':'No single matchup has enough compatible eligible player/statistic groups for this leg count. Lower the leg count or change your filters.',
 'payout-unreachable':'No compatible ticket in the searched pool reaches the minimum payout. Change a constraint explicitly to test another scenario.',
 'search-limit':'Search limit reached. Any displayed ticket is the best feasible incumbent found; optimality is unproven.',
 'incomplete-coverage':'Full coverage was requested, but some markets could not be verified. Retry or explicitly choose verified-market coverage.'};
export function failureStatus(data){
 const r=data.result,scope=r.gameMode==='same-game'?'the selected matchup':'the slate';
 const counts=`${r.diagnostics.eligible} eligible milestones; ${r.diagnostics.compatibleGroups} compatible groups; ${r.goal.legGoal} legs requested.`;
 const cap=r.search.truncatedPool?' Your explicit candidate cap limits this conclusion.':'';
 if(!data.coverageComplete){
  const missing=(data.coverage||[]).filter(v=>!['ready','empty'].includes(v.status));
  const labels={PTS:'Points',REB:'Rebounds',AST:'Assists',FG3M:'Threes'};
  const markets=[...new Set(missing.map(v=>labels[v.metric]||v.metric))].join(', ');
  const quota=missing.some(v=>v.errorCode==='OUT_OF_USAGE_CREDITS');
  return (quota?'The Odds API has no usage credits remaining. Fresh FanDuel prices require credits to be restored or the quota to reset. ':r.status==='incomplete-coverage'?'Full coverage was requested. ':'')+`Market data is incomplete for ${scope}${markets?': '+markets+' unavailable':''}. ${counts} A complete-market result cannot be established until the missing markets refresh.`+cap;
 }
 return (messages[r.status]||'No qualifying ticket found.')+' '+counts+cap+' '+evidenceNotice(r.diagnostics);
}
export function evidenceNotice(d,all=false){
 const excluded=[...(d?.evidenceExclusions||[])].sort((a,b)=>(a.effectiveGames??-1)-(b.effectiveGames??-1)||String(a.name).localeCompare(String(b.name)));
 if(!excluded.length)return '';
 const shown=all?excluded:excluded.slice(0,2);
 return `Automatic picks require ${MIN_EFFECTIVE_GAMES} effective appearances. Excluded: `+shown.map(p=>`${p.name||p.playerId} (${p.effectiveGames??'unknown'} effective)`).join('; ')+(shown.length<excluded.length?`; ${excluded.length-shown.length} more in the filter details`:'')+'. Thin-history lines remain available for manual selection.';
}
export function selectedMatchupNotice(game,now=Date.now()){
 if(!game||!(game.status===2||game.status===3||Date.parse(game.startsAt)<=now))return '';
 const label=game.away.abbreviation+' @ '+game.home.abbreviation,tip=new Date(game.startsAt).toLocaleString('en-CA',{weekday:'short',month:'short',day:'numeric',hour:'numeric',minute:'2-digit',timeZone:'America/Toronto'});
 return `${label}: pregame optimization is closed (scheduled ${tip} ET). Pregame estimates do not model current totals or remaining minutes. Browse props manually in Builder or select an upcoming game.`;
}
export function setupParlayLab(config){
 const form=$('parlay-lab-form'),fields=['funding','game-mode','stake','return','legs','hit','boost','pool','min-decimal','runtime','completeness'];
 let results=null,job=null,book='',busy=false,generation=0,signature='',preferences={},quotes={},profile='standard';
 try{preferences=JSON.parse(localStorage.getItem('courtside-parlay-exact-v1')||'{}')||{};}catch{}
 const metrics=()=>[...form.querySelectorAll('[name=lab-metric]:checked')].map(e=>e.value);
 const settings=()=>({book:config.getState().book,strategy:profile,funding:$('lab-funding').value,bonusStakeReturned:$('lab-bonus-returned').checked,gameMode:$('lab-game-mode').value,gameId:$('lab-game-mode').value==='same-game'?(config.getState().game||''):'',stake:Number($('lab-stake').value),returnGoal:Number($('lab-return').value),legCount:Number($('lab-legs').value),minHit:Number($('lab-hit').value),boost:Number($('lab-boost').value),minDecimal:Number($('lab-min-decimal').value),positiveEdge:$('lab-edge').checked,metrics:metrics(),poolLimit:Number($('lab-pool').value),maxRuntimeMs:Math.round(Number($('lab-runtime').value)*1000),completeness:$('lab-completeness').value,lockedLegs:$('lab-lock').checked?config.getSlip().legs:[]});
 const fingerprint=()=>JSON.stringify(settings());
 function save(){const previous=preferences[book]||{};preferences[book]={...previous,strategy:profile,profiles:{...previous.profiles,[profile]:{...Object.fromEntries(fields.map(f=>[f,$('lab-'+f).value])),bonusReturned:$('lab-bonus-returned').checked,lock:$('lab-lock').checked,edge:$('lab-edge').checked,metrics:metrics()}}};try{localStorage.setItem('courtside-parlay-exact-v1',JSON.stringify(preferences));}catch{}}
 function loadProfile(){
  const saved=preferences[book]||{},s=saved.profiles?.[profile]||(profile==='standard'?saved:{}),slip=config.getSlip(),moon=profile==='moonshot';
  const defaults={funding:moon?'bonus':slip.funding||'cash','game-mode':'same-game',stake:moon?MOONSHOT_PRESET.stake:slip.stake,return:moon?MOONSHOT_PRESET.returnGoal:slip.returnGoal,legs:moon?6:slip.legGoal,hit:moon?MOONSHOT_PRESET.minHit:70,boost:moon?0:slip.boost,pool:0,'min-decimal':moon?MOONSHOT_PRESET.minDecimal:1.2,runtime:10,completeness:'verified'};
  for(const f of fields)$('lab-'+f).value=s[f]??defaults[f];$('lab-strategy').value=profile;$('lab-bonus-returned').checked=s.bonusReturned??false;$('lab-lock').checked=s.lock??false;$('lab-edge').checked=s.edge??!moon;for(const e of form.querySelectorAll('[name=lab-metric]'))e.checked=(s.metrics||['PTS','REB','AST','FG3M']).includes(e.value);
 }

 function idle(){busy=false;$('lab-generate').disabled=false;$('lab-scan').disabled=false;$('lab-cancel').hidden=true;}
 function invalidate(message){generation++;if(job&&busy)void api('/api/parlay/cancel',{jobId:job.id}).catch(()=>{});idle();results=null;job=null;quotes={};$('lab-results').innerHTML='';$('lab-discovery-details').innerHTML='';if(message)$('lab-result-status').textContent=message;}
 function sync(){
  const state=config.getState();
  if(state.book!==book){if(book)invalidate('Sportsbook changed. Generate a new result.');book=state.book;profile=preferences[book]?.strategy==='moonshot'?'moonshot':'standard';loadProfile();}
  $('lab-book').value=book;const next=fingerprint();if(signature&&signature!==next&&(busy||results))invalidate('Matchup, constraints or locked selections changed. Generate again.');signature=next;
  const same=$('lab-game-mode').value==='same-game',game=config.getGames?.()?.find(g=>g.id===state.game);$('lab-matchup').textContent=same?(selectedMatchupNotice(game)||(state.game?`Selected matchup: ${game?game.away.abbreviation+' @ '+game.home.abbreviation:state.game}. All legs will come from this game.`:'Select a game from the NBA schedule above before generating a same-game parlay.')):'Multiple games: search across tonight’s pregame slate.';
  const bonus=$('lab-funding').value==='bonus';$('lab-bonus-terms').hidden=!bonus;$('lab-stake-label').textContent=bonus?'Free-bet amount · CAD':'Stake · CAD';$('lab-return-label').textContent=bonus?'Cash winnings target · CAD':'Minimum total return';const generateLabel=profile==='moonshot'?'Generate Moonshot':'Generate Optimal Parlay';if($('lab-generate').textContent!==generateLabel)$('lab-generate').textContent=generateLabel;$('lab-strategy-note').textContent=profile==='moonshot'?'Moonshot: accepts lower hit estimates to reach a much larger payout. The amount, cash target and leg count are editable. History and fresh-price checks still apply.':'Standard: prioritizes evidence and lower estimates while meeting your payout target.';
  $('lab-price-filter').textContent=`${$('lab-hit').value}% minimum hit · ${Number($('lab-min-decimal').value).toFixed(2)}× minimum individual odds · ${$('lab-edge').checked?'positive estimated edge required':'edge filter off'} · ${MIN_EFFECTIVE_GAMES}+ effective appearances · ranked by lower estimates (heuristic)`;
 }
 function details(data){
  const rows=data.coverage||[],r=data.result,search=r?.search,d=r?.diagnostics;
  $('lab-discovery-details').innerHTML=`<details class="lab-assumptions"><summary>Coverage, filters &amp; search details</summary><p>${data.progress?.verified||0}/${data.progress?.total||0} markets verified. ${data.coverageComplete?'Full selected-slate coverage verified.':'Incomplete or still loading; unknown markets are not confirmed empty.'}</p><ul class="lab-market-coverage">${rows.map(v=>`<li>${esc(v.gameId)} · ${esc(v.metric)} · ${esc(v.status)}${v.reused?' · cached':''}${v.error?' · '+esc(v.error):''}</li>`).join('')}</ul>${d?`<p>Sequential funnel (newest observation retained before filters): ${Object.entries(d.funnel).map(([k,n])=>esc(k)+': '+n).join(' → ')}. Final: ${d.eligible} milestones / ${d.compatibleGroups} compatible groups.</p><p>Independent exclusions (overlap): ${Object.entries(d.independentExclusions).map(([k,n])=>esc(k)+': '+n).join(' · ')}. Duplicate observations: ${d.duplicateContracts}. Upstream identity exclusions: ${d.upstreamIdentityExclusions}. ${esc(d.note)}</p><p>${esc(evidenceNotice(d,true))}</p>`:''}${search?`<p>${esc(search.method)} · ${esc(search.completion)} · ${(search.durationMs/1000).toFixed(3)}s · ${search.nodes.toLocaleString()} nodes · ${search.evaluatedTickets.toLocaleString()} complete tickets. ${search.consideredCandidates}/${search.eligibleCandidates} eligible milestones considered. Cap: ${search.poolLimit||'none'}.</p><p>Uncertainty ranking score ${search.objectiveValue==null?'unavailable':pct(search.objectiveValue)} · upper bound ${pct(search.scoreUpperBound)} · remaining absolute gap ${search.absoluteScoreGap==null?'unavailable':(search.absoluteScoreGap*100).toFixed(6)+' pp'}. ${search.provenOptimalWithinPool?'Search proof within considered pool.':'No optimality proof.'} Scope: ${esc(search.scope)} · ${search.gameMode==='same-game'?'selected matchup '+search.gameId:'multiple games allowed'}. ${esc(search.secondary)}</p><p>Optimizer ${esc(r.optimizerVersion)} · policy ${esc(r.selectionPolicyVersion)}. ${r.warnings.map(esc).join(' ')}</p>`:''}</details>`;
 }
 function certification(r){const s=r.search;return s.provenOptimal?'Proven optimal'+(r.gameMode==='same-game'?' same-game ticket':'')+' · uncertainty ranking heuristic':s.provenOptimalWithinPool?'Proven within '+(s.truncatedPool?'capped pool':'verified markets')+' · '+(r.gameMode==='same-game'?'selected-game':'full-slate')+' optimum unproven':'Approximate · optimality unproven';}
 function ticketMarkup(t,index,primary,r){
  const labels=[];if(r.objectives.hypotheticalExpectedProfit[0]?.id===t.id)labels.push('Highest hypothetical expected profit found');if(r.objectives.conservative[0]?.id===t.id)labels.push('Conservative heuristic found');
  const header=primary?`${r.strategy==='moonshot'?'MOONSHOT · BEST':'BEST'} ${t.legs.length}-LEG ${r.gameMode==='same-game'?'SAME-GAME PARLAY':'COMBINATION'}`:'Alternative · '+(labels.join(' · ')||'best found');
  return `<article class="lab-ticket ${primary?'lab-ticket-primary':''}"><div class="lab-ticket-heading"><h4>${esc(header)}</h4></div><p class="lab-objective">${primary?esc(certification(r)):'Bounded alternative · no optimality proof'}</p><p class="lab-primary-context">${r.gameMode==='same-game'?'<strong>'+esc(t.legs[0].gameLabel||t.legs[0].gameId)+'</strong> · ':''}${esc(book==='fanduel'?'FanDuel':'bet365')} · ${money(r.goal.stake)} ${r.goal.funding==='bonus'?'free bet':'stake'} · ${money(r.goal.returnGoal)} ${r.goal.funding==='bonus'?'cash-winnings target':'target'} · ${r.goal.boost}% boost</p><ul class="lab-legs">${t.legs.map((l,i)=>`<li><div><strong>${esc(l.name)} <b>${l.threshold}+ ${l.metric==='FG3M'?'3PM':esc(l.metric)}</b></strong><small>${esc(l.gameLabel)}</small></div><span>${esc(formatAmerican(l.american))}<small>${pct(t.individualProbabilities[i])} mean estimate</small><small>Lower ${pct(l.recommendation.lower/100)} · ${interactiveEvidence(l).effectiveGames} effective games</small></span></li>`).join('')}</ul><dl class="lab-ticket-metrics"><div><dt>Selection score · lower-estimate product</dt><dd>${pct(t.conservativeJointHeuristic)}</dd></div><div><dt>Mean estimate · independence</dt><dd>${pct(t.independentProbability)}</dd></div><div><dt>${r.goal.funding==='bonus'?'Hypothetical cash winnings':'Hypothetical total return'}</dt><dd>${money(t.hypotheticalReturn)}</dd></div><div><dt>Hypothetical combined odds</dt><dd>${esc(formatAmerican(americanOdds(t.combinedDecimal)))}</dd></div><div><dt>Above hypothetical target</dt><dd>${money(t.hypotheticalReturn-r.goal.returnGoal)}</dd></div></dl><p class="lab-basis">${r.goal.funding==='bonus'?(r.goal.bonusStakeReturned?'Free-bet winnings include the promotional stake under your selected offer terms.':'Free-bet winnings exclude the promotional stake.')+' No cash stake is deducted. ':''}Selected using lower estimates after the history screen. The selection score is a ranking heuristic, not the ticket’s win probability. The return target is a minimum; equal scores prefer the higher mean, then the smaller qualifying return.</p><p class="lab-goal is-met" data-lab-payout-status="${index}">Hypothetical payout target achieved.</p><button type="button" class="button-outline" data-lab-copy="${index}">${primary?'Copy All Legs to Betslip':'Copy alternative to betslip'}</button><details class="lab-assumptions"><summary>Actual sportsbook quote &amp; assumptions</summary><label class="lab-quote-label">Actual full-ticket American quote, before boost<input data-lab-quote="${index}" inputmode="text" placeholder="e.g. +700" aria-label="Actual full-ticket quote for combination ${index+1}"></label><p data-lab-quote-status="${index}">No actual quote entered. Individual-price products are hypothetical; same-game pricing may differ.</p><p>${r.goal.funding==='bonus'?'Hypothetical expected cash winnings':'Hypothetical expected profit'}: ${money(t.hypotheticalExpectedProfit)} — independence and multiplied-price assumptions. Positive EV is not established. Product of individual lower estimates: ${pct(t.conservativeJointHeuristic)} — heuristic, not a validated joint interval.</p><p>${t.warnings.map(esc).join(' ')} ${r.warnings.map(esc).join(' ')}</p></details></article>`;
 }
 function updateQuote(index){
  const t=results.tickets[index],input=$('lab-results').querySelector(`[data-lab-quote="${index}"]`),out=$('lab-results').querySelector(`[data-lab-quote-status="${index}"]`),badge=$('lab-results').querySelector(`[data-lab-payout-status="${index}"]`);quotes[t.id]=input.value.trim();
  if(!input.value.trim()){out.textContent='No actual quote entered. Individual-price products are hypothetical; same-game pricing may differ.';badge.textContent='Hypothetical payout target achieved.';badge.classList.add('is-met');return;}
  try{const decimal=parlayPrice(t.legs,input.value.trim()).decimal,total=cashWinnings(decimal,results.result.goal),met=total+1e-8>=results.result.goal.returnGoal;badge.textContent=`Actual quote return ${money(total)} · ${met?'payout target achieved':'BELOW your '+money(results.result.goal.returnGoal)+' target'}`;badge.classList.toggle('is-met',met);out.textContent=`Actual quote: ${money(total)} total return · ${results.result.goal.funding==='bonus'?(results.result.goal.bonusStakeReturned?'Free-bet stake included.':'Free-bet stake excluded.'):pct(results.result.goal.stake/total)+' break-even after boost.'} ${met?'Quoted payout meets your target.':'Quoted payout is below target; this ticket does not meet the real-price requirement.'} Optimality under unknown sportsbook SGP prices is not established.`;out.classList.toggle('lab-quote-missed',!met);}catch(e){out.textContent=e.message;badge.textContent='Enter a valid actual quote to check its payout.';badge.classList.remove('is-met');}
 }

 function render(data){
  const r=data.result;results={result:r,tickets:[r.primary,...r.alternatives].filter(Boolean)};details(data);
  $('lab-result-status').textContent=r.primary?certification(r)+`. ${r.gameMode==='same-game'?'All '+r.primary.legs.length+' legs: '+(r.primary.legs[0].gameLabel||r.primary.legs[0].gameId)+'. ':''}${r.diagnostics.eligible} eligible milestones across ${data.eligibleGames??data.games} eligible pregame games. Hypothetical payout requirement met.`:failureStatus(data);
  $('lab-results').innerHTML=r.primary?ticketMarkup(r.primary,0,true,r)+(r.alternatives.length?`<details class="lab-alternatives"><summary>Optional alternatives · best found</summary>${r.alternatives.map((t,i)=>ticketMarkup(t,i+1,false,r)).join('')}</details>`:''):'';
  const slip=config.getSlip();if(r.primary&&slip.quoted.trim()&&!slip.quoteNeedsCheck&&ticketIdentity(slip.legs)===r.primary.id){const input=$('lab-results').querySelector('[data-lab-quote="0"]');input.value=slip.quoted;updateQuote(0);}
  if(r.primary)requestAnimationFrame(()=>requestAnimationFrame(()=>$('lab-results').scrollIntoView({block:'start',behavior:'instant'})));
 }
 async function generate(event){
  event?.preventDefault();if(busy||!form.reportValidity())return;sync();save();if(settings().gameMode==='same-game'&&!settings().gameId){$('lab-result-status').textContent='Select a game from the NBA schedule above first.';return;}if(!metrics().length){$('lab-result-status').textContent='Select at least one statistical category.';return;}
  const cutoff=settings().gameMode==='same-game'?selectedMatchupNotice(config.getGames?.()?.find(g=>g.id===settings().gameId)):'';if(cutoff){invalidate(cutoff);return;}
  invalidate();const version=++generation;busy=true;$('lab-generate').disabled=true;$('lab-scan').disabled=true;$('lab-cancel').hidden=false;$('lab-result-status').textContent=settings().gameMode==='same-game'?'Checking the selected NBA matchup…':'Retrieving the current NBA slate…';$('lab-coverage').textContent=settings().gameMode==='same-game'?'Discovering markets for the selected game.':'Automatic full-slate discovery starting.';requestAnimationFrame(()=>$('lab-result-status').scrollIntoView({block:'center',behavior:'instant'}));
  try{
   let data=await api('/api/parlay/optimize',settings());job=data;
   while(version===generation&&data.status==='loading'){
    const p=data.progress;$('lab-coverage').textContent=`Loading NBA markets: ${p.completed}/${p.total} finished · ${p.verified} verified · ${book==='fanduel'?'FanDuel':'bet365'} · ${data.games??'…'} games · ${metrics().map(m=>m==='FG3M'?'3PM':m).join(' / ')}`;
    $('lab-result-status').textContent=data.phase==='optimizing'?`Evaluating ${data.offeredContracts} offered contracts, applying your filters and exact leg count…`:'Discovering fresh pregame prices and waiting for NBA Bayesian estimates…';details(data);
    await new Promise(resolve=>setTimeout(resolve,700));if(version!==generation)return;data=await api('/api/parlay/jobs/'+data.id);job=data;
   }
   if(version!==generation)return;if(data.status!=='ready')throw new Error(data.error||'Interactive search cancelled');idle();const p=data.progress;$('lab-coverage').textContent=`${p.verified}/${data.eligibleMarkets??p.total} current markets verified · ${data.coverageComplete?'complete selected-slate coverage':'incomplete coverage; verified markets only'} · ${book==='fanduel'?'FanDuel':'bet365'}`;render(data);
  }catch(error){if(version===generation){idle();$('lab-result-status').textContent=error.message;}}
 }
 $('lab-results').addEventListener('input',e=>{if(e.target.matches('[data-lab-quote]'))updateQuote(Number(e.target.dataset.labQuote));});
 $('lab-results').addEventListener('click',async event=>{
  const button=event.target.closest('[data-lab-copy]');if(!button||!results||!job)return;button.disabled=true;
  try{const ticket=results.tickets[Number(button.dataset.labCopy)],quote=quotes[ticket.id]||'';if(quote)parlayPrice(ticket.legs,quote);const verified=await api('/api/parlay/verify',{jobId:job.id,ticketId:ticket.id});config.copyToSlip(verified.legs,{...verified.settings,actualQuote:quote});config.notify('All '+verified.legs.length+' legs copied to your '+(book==='fanduel'?'FanDuel':'bet365')+' slip.');}
  catch(error){$('lab-result-status').textContent=error.message;config.notify(error.message);}finally{button.disabled=false;}
 });
 form.addEventListener('submit',generate);form.addEventListener('input',event=>{if(!['lab-book','lab-strategy'].includes(event.target.id)){save();sync();}});form.addEventListener('change',event=>{if(!['lab-book','lab-strategy'].includes(event.target.id)){save();sync();}});
 $('lab-strategy').addEventListener('change',()=>{save();profile=$('lab-strategy').value;invalidate('Mode changed. Generate a new result.');loadProfile();save();sync();});
 $('lab-book').addEventListener('change',()=>config.onBook($('lab-book').value));$('lab-scan').addEventListener('click',generate);$('lab-cancel').addEventListener('click',()=>invalidate('Discovery cancelled. Shared backend cache jobs may finish for other users.'));
 $('parlay-lab').addEventListener('toggle',()=>{if($('parlay-lab').open)sync();});sync();return{sync};
}
