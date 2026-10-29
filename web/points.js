import {applyResearchSelection,researchSelectionStamp} from './research-selection.mjs';
import {sweatPlaceholder} from './market-sweat.mjs';
import {setupMarketSweat} from './market-sweat.js';
import {slipLegMarkup} from './slip-leg.mjs';
import {marketEvidenceLabel} from './md-refinement.mjs';
import {marketSession} from './market-session.mjs';
import {marketPlayerCell} from './market-player-row.mjs';
import {readContext,rememberContext,contextValidity} from './workspace-context.mjs';
import {stateView,marketEmptyState} from './ux-states.mjs';
import {probabilityComparison,percentProbability} from './ux-probability.mjs';
import {heatmapURL} from './milestone-heatmaps.mjs';
import {deferredFeature} from './deferred-feature.mjs';
import {loadStyle} from './lazy-style.mjs';
import {startMeasure} from './performance-client.mjs';
import {setupPricingCapture} from './pricing-capture.js';
import {withPregame,pregameMarkup,startPregame} from './pregame-intelligence.mjs';
import {setupMarketCoverage} from './market-coverage.js';
import {selectedSuggestionBoards,selectedSuggestionRows} from './suggestion-context.mjs';
import {setupDeferredAdvisor} from './deferred-advisor.mjs';
import {playerAvatar,teamLogo,teamBadge,matchupIdentity,oddsPresentation,setIdentityHTML} from './sports-identity.mjs';
import {setupMobileMarkets,setupMobileSuggestions,mobileBetting} from './mobile-markets.js';
import {setupShadow} from './shadow-client.js';
import {formatAmerican,americanOdds,parlayPrice,applyProfitBoost,replacePlayerLeg,priceAvailable,priceSelectable,pricePhase,isInPlay,priceStatus,priceTimestamp,priceRefreshDue,reconcileLegPrices,restoreLegs} from './points-math.mjs';
import {setupBetLog,syncBetLogButton} from './bet-log.js';
import {liveProgress,statsStale,gamePhase} from './live-stats.mjs';
import {rankLegs,candidateKind,DEFAULT_MIN_LEG_DECIMAL,interactiveEvidence,MIN_EFFECTIVE_GAMES} from './interactive-evidence.mjs';
import {fundedTicketGoal as ticketGoal,cashWinnings} from './ticket-funding.mjs';
import {aggregateCandidates,CORE_METRICS,ticketIdentity} from './candidate-pool.mjs';
import {scanMarkets} from './scan-markets.mjs';
import {quoteSnapshot,checkExactQuote} from './sgp-pricing.mjs';
import {assertSGP} from './sgp-contracts.mjs';
import {coverageText} from './market-coverage.mjs';
import {replaceTicketSelections} from './ticket-selections.mjs';
const $=id=>document.getElementById(id);
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pct=v=>v==null?'—':Number(v).toFixed(0)+'%';
const estimate=v=>v==null?'—':Number(v).toFixed(1)+'%';
const money=v=>new Intl.NumberFormat('en-CA',{style:'currency',currency:'CAD',maximumFractionDigits:2}).format(v);
const margin=v=>v==null?'—':(v>=0?'+':'')+Number(v).toFixed(1)+' pp';
let mobileMarkets=null,mobileSuggestions=null,marketSweat=null;
let boardPollStarted=0,boardPollCount=0,lastGridHTML='',lastSlipHTML='';
let options,board=null,key='',generation=0,pollTimer=null,boardController=null,legs=[],quoted='',format='american',target='',scanGeneration=0,scanning=false,minHit=70;
let minLegDecimal=DEFAULT_MIN_LEG_DECIMAL;
let recommendationScope='category',parlayLab=null,shadow=null,scanPromise=null,scanContext='',scanMetrics=[];
let activeBook='fanduel',drafts={},boostCapMeta=null,marketCoverage=null;
const boards=new Map();
const liveGames=new Map(),liveLoading=new Set(),liveAttempts=new Map(),liveErrors=new Set();
let betslipAdvisor=null;
let slipRefreshing=false,quoteNeedsCheck=false,quoteMeta=null,boardRefreshAttempt=0;
const slipPriceErrors=new Set(),slipPriceAttempts=new Map();
const priceGroup=leg=>(leg.book||'fanduel')+'|'+leg.gameId+'|'+(leg.metric||'PTS');
const priceTime=stamp=>new Date(stamp).toLocaleTimeString('en-CA',{hour:'numeric',minute:'2-digit',timeZone:'America/Toronto'})+' ET';
const sample=s=>s?.n?`${s.hits}/${s.n} · ${pct(s.pct)}`:'No sample';
const price=r=>format==='decimal'?Number(r.decimal).toFixed(2):formatAmerican(r.american);
const tier=r=>!priceAvailable(r)?'Saved price':isInPlay(r)?'History only':r.recommendation?.status==='ready'&&!interactiveEvidence(r).supported?'Insufficient history':r.tier;
const currentBook=()=>options.sportsbooks.find(b=>b.key===options.getState().book);
const bookName=()=>currentBook().label;
const session=()=>marketSession(options.getState().game,options.getGames());
const reviewingSaved=()=>document.body.dataset.marketReference==='true';
const category=(metric=options.getState().prop)=>currentBook().categories.find(c=>c.metric===metric);
const unit=row=>category(row.metric||'PTS')?.short||row.metric;
const currentProgress=row=>liveProgress(liveGames.get(row.gameId),row);
const researchLink=(row,label=esc(row.name))=>row.playerId?`<button class="player-research-link" data-profile="${esc(row.playerId)}" data-profile-metric="${esc(row.metric||'PTS')}" data-research-target="${esc(row.threshold)}" data-research-contract="${esc(row.id)}" data-explorer-game="${esc(row.gameId||'')}" data-explorer-book="${esc(row.book||'')}" title="Research ${esc(row.name)}">${playerAvatar(row,{size:26})}<span class="identity-copy">${label}</span>${teamLogo(row.team,{size:18})}</button><a class="heatmap-shortcut" href="${esc(heatmapURL(row))}" title="Milestone heatmap for ${esc(row.name)}" aria-label="Milestone heatmap for ${esc(row.name)}">▦</a>`:label;
function bindResearchLinks(root){
 root.querySelectorAll('[data-profile]').forEach(button=>button.onclick=()=>options.onResearch(button.dataset.profile,button.dataset.profileMetric));
}
function currentText(row){
 const progress=currentProgress(row);
 if(!progress)return '';
 if(progress.value===null)return progress.progress;
 return `${progress.stale?'Saved: ':''}${progress.value} ${unit(row)} ${progress.final?'final':'now'} · ${progress.progress.toLowerCase()}`;
}
function playerCurrent(row){
 const progress=currentProgress(row);
 if(!progress)return '';
 const player=progress.player;
 return `<small class="player-current ${progress.stale?'is-stale':''}">${progress.stale?'Saved: ':''}${progress.value??'—'} ${esc(unit(row))} ${progress.final?'final':'now'}</small><small>${progress.value===null?esc(progress.progress):`${esc(player?.minutes??'—')} MIN${player?.fouls!=null?' · '+player.fouls+' PF':''}`}</small>`;
}
function renderLiveGame(){
 const gameId=options.getState().game,panel=$('live-game'),snapshot=liveGames.get(gameId);
 panel.hidden=!gameId||session().parked;if(panel.hidden)return;
 const loading=liveLoading.has(gameId),stale=snapshot?statsStale(snapshot):false,game=snapshot?.game;
 const scheduled=options.getGames()?.find(item=>item.id===gameId)||(board?.game?.id===gameId?board.game:null);
 panel.classList.toggle('is-stale',stale);panel.classList.toggle('is-halftime',Boolean(game?.halftime));
 panel.classList.toggle('is-error',liveErrors.has(gameId));
 $('live-refresh').disabled=loading;
 $('live-refresh').textContent=loading?'↻ Checking stats…':'↻ Refresh stats';
 $('live-phase').textContent=snapshot?(stale?'Saved · ':'')+(game.status===1?'Pregame':gamePhase(snapshot)):liveErrors.has(gameId)?'Unavailable':'Checking';
 $('live-phase').title=snapshot?gamePhase(snapshot):'';
 const teams=game||scheduled;
 setIdentityHTML($('live-score'),teams?matchupIdentity(teams,{size:36,score:game?.status===2||game?.status===3}):'');
 const startsAt=Date.parse(scheduled?.startsAt),pregame=(game||scheduled)?.status===1;
 $('live-tipoff').hidden=!pregame||!Number.isFinite(startsAt);
 $('live-tipoff').textContent=Number.isFinite(startsAt)?priceTime(startsAt):'';
 $('live-game-time').hidden=!Number.isFinite(startsAt);
 $('live-game-time').textContent=Number.isFinite(startsAt)?new Date(startsAt).toLocaleString('en-CA',{weekday:'short',month:'short',day:'numeric',hour:'numeric',minute:'2-digit',timeZone:'America/Toronto'})+' ET':'';
 const checked=snapshot?new Date(snapshot.fetchedAt).toLocaleTimeString('en-CA',{hour:'numeric',minute:'2-digit',second:'2-digit',timeZone:'America/Toronto'})+' ET':'';
 $('live-check').textContent=loading?'Checking stats…':liveErrors.has(gameId)?'Stats unavailable':stale?'Saved stats':snapshot?'Stats '+priceTime(snapshot.fetchedAt):'Checking stats…';
 $('live-check').title=snapshot?`${snapshot.source} · Checked ${checked}`:'';
 $('live-status').textContent=snapshot?`${snapshot.source} · Stats checked ${checked}. `+(stale?'Saved totals; check for a newer snapshot. ':game.status===3?'Final box score shown for context. ':'Checks every 30s while visible. ')+(game.status===1?'Current totals appear after tip-off.':'Targets are full-game totals, including what the player already has.'):liveErrors.has(gameId)?'Current-game totals could not load. Retry stats; odds and NBA history remain available.':'Checking the current game’s score and player totals…';
 $('live-odds-time').textContent=board?.pricesAt?`${bookName()} ${category().short} · Prices checked ${priceTime(board.pricesAt)}${board.warning||!(board.rows||[]).some(r=>priceAvailable(r))?' · saved prices':''}.`:board?.status==='loading'?`${bookName()} prices are loading.`:`No ${bookName()} prices loaded for this category.`;
 $('live-box-details').hidden=!snapshot||game.status===1;
 $('live-box-metric').textContent=category().short+(stale?' · saved':'');
 if(!snapshot)return;
 const players=Object.values(snapshot.players||{}).sort((a,b)=>a.team.localeCompare(b.team)||a.name.localeCompare(b.name));
 $('live-box').innerHTML=`<table class="live-box-table"><thead><tr><th>PLAYER</th><th>${esc(category().short)}</th><th>MIN</th><th>PF</th></tr></thead><tbody>${players.map(p=>`<tr><td>${esc(p.name)}<br><small>${esc(p.team)}${p.didNotPlay?(game.status===3?' · DNP':' · No stats yet'):''}</small></td><td>${p.metrics?.[options.getState().prop]??'—'}</td><td>${esc(p.minutes??'—')}</td><td>${p.fouls??'—'}</td></tr>`).join('')}</tbody></table>`;
}
function setMarketStatus(message,attention=false){
 $('points-status').textContent=message;
 $('points-alert').textContent=attention?message:'';
 $('points-alert').hidden=!attention;
}
async function refreshLiveStats(manual=false){
 const gameId=options.getState().game;
 if(!gameId||session().parked||session().mode==='loading'||liveLoading.has(gameId)||(!manual&&document.visibilityState==='hidden'))return;
 const snapshot=liveGames.get(gameId),now=Date.now();
 const interval=snapshot?.game?.status===3?300000:28000;
 if(!manual&&now-(liveAttempts.get(gameId)||0)<interval)return;
 liveAttempts.set(gameId,now);liveLoading.add(gameId);renderLiveGame();
 try{
  const response=await fetch('/api/live-game?'+new URLSearchParams({game:gameId,...(manual?{refresh:'1'}:{})}),{signal:AbortSignal.timeout(25000)}),data=await response.json();
  if(!response.ok||data.gameId!==gameId||!data.game)throw new Error('Live stats unavailable');
  liveGames.set(gameId,data);liveErrors.delete(gameId);
 }catch{
  liveErrors.add(gameId);if(snapshot)liveGames.set(gameId,{...snapshot,stale:true});
 }finally{
  liveLoading.delete(gameId);
  if(options.getState().game===gameId){render();renderSlip();}
 }
}
function renderCategoryTabs(){
 const selected=options.getState().prop;
 const focused=document.activeElement?.closest('#points-categories [role="tab"]');
 $('points-categories').querySelectorAll('[role="tab"]').forEach(button=>{
  const active=button.dataset.category===selected;
  button.setAttribute('aria-selected',String(active));
  button.tabIndex=focused?(button===focused?0:-1):(active?0:-1);
 });
 $('points-results').setAttribute('aria-labelledby','prop-tab-'+selected);
}
function renderTargets(){
 const thresholds=category().targets||[...new Set(allRows().map(r=>r.threshold))].sort((a,b)=>a-b);
 if(target&&thresholds.length&&!thresholds.includes(Number(target))){target='';rememberContext({target:''});options.notify('Saved milestone filter is not offered in this category. All available targets are shown.');}
 $('points-target').innerHTML='<option value="">All targets</option>'+thresholds.map(n=>`<option value="${n}">${n}+ ${esc(category().short)}</option>`).join('');
 $('points-target').value=target;
}
function remember(){
 if(!options)return;
 drafts[activeBook]={legs,quoted,quoteNeedsCheck,quoteMeta,boostCapMeta,stake:$('ticket-stake').value,boost:$('ticket-boost').value,returnGoal:$('ticket-goal-return').value,legGoal:$('ticket-goal-legs').value,funding:$('ticket-funding').value,bonusStakeReturned:$('ticket-bonus-returned').checked};
 try{
  localStorage.setItem('courtside-book-drafts-v1',JSON.stringify(drafts));
  if(activeBook==='fanduel')localStorage.setItem('courtside-points-slip-v1',JSON.stringify(legs));
 }catch{}
}
function loadBookDraft(book){
 activeBook=book;
 const draft=drafts[book]||{};
 boostCapMeta=draft.boostCapMeta||null;
 let stored=draft.legs;
 if(!stored&&book==='fanduel')try{stored=JSON.parse(localStorage.getItem('courtside-points-slip-v1')||'[]');}catch{}
 legs=restoreLegs(stored,currentBook().categories,book);
 quoted=typeof draft.quoted==='string'?draft.quoted:'';quoteNeedsCheck=!!draft.quoteNeedsCheck;quoteMeta=draft.quoteMeta||null;
 $('ticket-stake').value=!legs.length&&draft.stake==='20'?'25':draft.stake??'25';$('ticket-boost').value=draft.boost??'0';$('ticket-quote').value=quoted;
 $('ticket-funding').value=draft.funding==='bonus'?'bonus':'cash';$('ticket-bonus-returned').checked=!!draft.bonusStakeReturned;
 $('ticket-goal-return').value=draft.returnGoal??'200';$('ticket-goal-legs').value=draft.legGoal??'6';
}
function cacheBoard(cacheKey,data){
 const identity=[data.game?.id,data.season,data.seasonType,data.metric,data.book||'fanduel'].join('|');
 if(identity!==cacheKey)throw new Error('The returned odds do not match the selected sportsbook or category. Refresh prices to retry.');
 const previous=boards.get(cacheKey);
 const shown=data.status==='loading'&&!data.rows?.length&&previous?.rows?.length?{...data,rows:previous.rows,pricesAt:previous.pricesAt}:data;
 boards.set(cacheKey,shown);if(cacheKey===key)board=shown;
 if(data.pricesAt&&(data.rows?.length||data.status==='ready')){
  const group=(data.book||'fanduel')+'|'+data.game.id+'|'+data.metric;
  if(data.warning||(data.rows||[]).some(row=>row.priceStale))slipPriceErrors.add(group);else slipPriceErrors.delete(group);
  const synced=reconcileLegPrices(legs,data.rows||[],{book:data.book||'fanduel',gameId:data.game.id,metric:data.metric,checkedAt:data.pricesAt,complete:true});
  if(synced.changed){legs=synced.legs;remember();}
  if(synced.oddsChanged&&quoted.trim())quoteNeedsCheck=true;
 }
 renderSlip();
}
async function refreshSlipPrices(manual=false,requestedGroups=null){
 if(slipRefreshing||!legs.length)return;
 const groups=[...new Map(legs.filter(leg=>leg.gameStatus!==3).map(leg=>[priceGroup(leg),{book:leg.book||'fanduel',game:leg.gameId,metric:leg.metric||'PTS'}])).entries()].filter(([id])=>!requestedGroups||requestedGroups.has(id));
 if(!groups.length)return;
 slipRefreshing=true;renderSlip();
 const state={...options.getState()};let next=0;
 const work=async()=>{while(next<groups.length){
  const [id,group]=groups[next++];
  if(!legs.some(leg=>priceGroup(leg)===id))continue;
  slipPriceAttempts.set(id,Date.now());
  const cacheKey=[group.game,state.season,state.type,group.metric,group.book].join('|');
  let first=true;
  try{
   const deadline=Date.now()+45000;
   while(Date.now()<deadline){
    const params=new URLSearchParams({...group,season:state.season,type:state.type});if(first)params.set('refresh','1');first=false;
    const response=await fetch('/api/prop-board?'+params,{signal:AbortSignal.timeout(20000)}),data=await response.json();
    if(!response.ok||data.status==='error')throw new Error('Price check unavailable');
    cacheBoard(cacheKey,data);if(cacheKey===key)render();
    if(data.rows?.length||data.status==='ready')break;
    await new Promise(resolve=>setTimeout(resolve,1200));
   }
   if(first||Date.now()>=deadline)throw new Error('Price check timed out');
  }catch{slipPriceErrors.add(id);}
 }};
 try{await Promise.all(Array.from({length:Math.min(2,groups.length)},work));}
 finally{
  slipRefreshing=false;renderSlip();
  if(board?.status==='loading'){clearTimeout(pollTimer);pollTimer=setTimeout(()=>pollCurrent(generation),1200);}
  if(manual&&legs.length)options.notify([...slipPriceErrors].some(id=>legs.some(leg=>priceGroup(leg)===id))?'Could not check every market. Saved odds remain available.':'Betslip odds checked.');
 }
}
function maybeRefreshSlip(){
 if(slipRefreshing||document.visibilityState==='hidden')return;
 const now=Date.now(),due=new Set(legs.filter(leg=>priceRefreshDue(leg,slipPriceAttempts.get(priceGroup(leg))||0,now)).map(priceGroup));
 if(due.size)void refreshSlipPrices(false,due);
}
function maybeRefreshBoard(){
 if(session().parked||!board?.game||document.visibilityState==='hidden'||board.game.status===3||!isInPlay({startsAt:board.game.startsAt,gameStatus:board.game.status})||board.status==='loading')return;
 const now=Date.now();
 if(now-boardRefreshAttempt<60000||now-Date.parse(board.pricesAt)<60000)return;
 boardRefreshAttempt=now;void pollCurrent(generation,true);
}
function allRows(){return selectedSuggestionRows(boards.values(),options.getState()).map(withPregame);}
function unifiedPool(filters={}){
 const s=options.getState();
 return aggregateCandidates([...boards.values()].map(b=>({...b,rows:(b.rows||[]).map(withPregame)})),{games:options.getGames()||[],season:s.season,seasonType:s.type,book:s.book,minHit:0,minDecimal:1,...filters});
}
function suggestionPool(){
 const s=options.getState(),game=(options.getGames()||[]).find(g=>g.id===s.game)||(board?.game?.id===s.game?board.game:null);
 return unifiedPool({games:game?[game]:[]});
}
const suggestionRows=()=>recommendationScope==='unified'?suggestionPool().candidates:allRows();
const scanIdentity=()=>{const s=options.getState();return [s.season,s.type,s.book,(options.getGames()||[]).map(g=>g.id).join(',')].join('|');};
function add(row){
 if(!priceSelectable(row)){options.notify('This selection has no valid price.');return;}
 if(!priceAvailable(row))options.notify(`Added with a saved price. Enter your ${bookName()} ticket quote for an accurate return.`);
 const existing=legs.find(l=>l.id===row.id);
 if(existing){legs=legs.filter(l=>l.id!==row.id);}
 else{
  const changed=replacePlayerLeg(legs,row);
  if(changed.length>8){options.notify('Keep the shortlist to eight legs or fewer.');return;}
  const replaced=changed.length===legs.length;legs=changed;
  if(replaced)options.notify(`Replaced the existing ${category(row.metric).label.toLowerCase()} target for this player.`);
 }
 quoted='';quoteNeedsCheck=false;quoteMeta=null;$('ticket-quote').value='';remember();render();renderSlip();
}
function goalState(ignoreQuote=false){
 return ticketGoal({funding:$('ticket-funding').value,bonusStakeReturned:$('ticket-bonus-returned').checked,stake:$('ticket-stake').value,returnGoal:$('ticket-goal-return').value,legGoal:$('ticket-goal-legs').value,boost:$('ticket-boost').value,legs,quoted:ignoreQuote?'':quoted});
}
function ranked(){
 let goal;try{goal=goalState(true);}catch{}
 return rankLegs(suggestionRows(),{minHit,minDecimal:minLegDecimal,payoutPace:goal?.payoutPace??1,target:recommendationScope==='unified'?'':target});
}
function renderGoal(){
 const label=$('ticket-goal-label'),progress=$('ticket-goal-progress');
 try{
  const goal=goalState();
  label.textContent=money(goal.returnGoal)+' · '+goal.legGoal+' legs';
  progress.classList.toggle('is-met',goal.returnMet);
  const pace=goal.payoutPace>1.00001?formatAmerican(americanOdds(goal.payoutPace)):'any price';
  progress.textContent=!legs.length?`${goal.requiredDecimal.toFixed(2)}× before boost · about ${pace} per leg`:
   `${legs.length}/${goal.legGoal} legs · ${goal.quoteUsed?'Return':'Est. return'} ${money(goal.estimatedReturn)} / ${money(goal.returnGoal)}. `+
   (goal.returnMet?'Return goal reached.':goal.remainingSlots?`${goal.remainingSlots} slots left · about ${pace} average needed.`:`${money(goal.returnGoal-goal.estimatedReturn)} short of the goal.`);
 }catch(error){label.textContent='Set goal';progress.classList.remove('is-met');progress.textContent=error.message;}
}
function modelDetails(r){
 const m=r.recommendation,s=options.getState();
 return `<p class="candidate-model-note">${esc(interactiveEvidence(r).reason)}. ${interactiveEvidence(r).supported?'Lower estimates account for uncertainty in automatic ranking.':'Excluded from automatic recommendations; this line can still be selected manually.'}</p><div class="candidate-evidence"><span>Estimated hit chance <b>${estimate(m.estimatedHit)}</b></span><span>Book break-even <b>${estimate(r.breakEven)}</b></span><span>Estimated margin <b>${margin(m.edge)}</b></span><span>Model 90% range <b>${estimate(m.lower)}–${estimate(m.upper)}</b></span><span>Est. return per $1 staked <b>${(m.estimatedROI>=0?'+':'−')+'$'+(Math.abs(m.estimatedROI)/100).toFixed(2)}</b></span><span>${esc(m.currentSeason)} · ${esc(m.seasonType)} <b>${sample(m.current)}</b></span><span>${esc(m.priorSeason)} · ${esc(m.seasonType)} <b>${sample(m.prior)}</b></span><span>Prior strength <b>${m.priorGames} equivalent games</b></span><span>Current season · last 10 <b>${sample(m.recent)}</b></span>${m.priorMinutes!=null&&m.currentMinutes!=null?`<span>Minutes · prior / recent current <b>${m.priorMinutes.toFixed(1)} / ${m.currentMinutes.toFixed(1)}</b></span>`:''}<span>Research ${esc(s.season)} · home/away <b>${sample(r.venue)}</b></span><span>Research ${esc(s.season)} · opponent <b>${sample(r.opponent)}</b></span></div><p class="candidate-flags">${esc(m.flags.join(' · ')||'No team or large minutes change detected.')}</p><p class="candidate-model-note">Provisional estimate. The range reflects model assumptions; availability and matchup effects are not modeled.</p>`;
}
function updateCandidateHint(){
 const rail=$('points-candidates');
 const scrollable=!mobileBetting.matches&&rail.scrollWidth>rail.clientWidth+1;
 $('points-candidate-controls').hidden=!scrollable;
 $('points-candidate-hint').hidden=!scrollable;
 updateCandidateNavigation();
 fitCandidateOdds();
}
function updateCandidateNavigation(){
 const rail=$('points-candidates');
 $('points-candidates-previous').disabled=rail.scrollLeft<=1;
 $('points-candidates-next').disabled=rail.scrollLeft+rail.clientWidth>=rail.scrollWidth-1;
}
function scrollCandidates(direction){
 const rail=$('points-candidates'),card=rail.querySelector('.point-candidate');
 if(!card)return;
 const step=card.getBoundingClientRect().width+(parseFloat(getComputedStyle(rail).columnGap)||0);
 rail.scrollBy({left:direction*step*Math.max(1,Math.floor(rail.clientWidth/step)),behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
}
function fitCandidateOdds(){
 if(matchMedia('(max-width: 900px)').matches)return;
 $('points-candidates').querySelectorAll('.candidate-odds').forEach(label=>{
  label.style.fontSize='';
  if(!label.clientWidth)return;
  const text=label.firstElementChild,available=label.clientWidth-1;
  const width=text.getBoundingClientRect().width;
  if(width>available){
   const font=parseFloat(getComputedStyle(label).fontSize);
   label.style.fontSize=Math.max(10,Math.floor(font*available/width))+'px';
  }
 });
}
function renderScopeChooser(){
 const select=$('points-scope'),metric=options.getState().prop;
 const markup=mobileBetting.matches?'<option value="unified">All four stats</option>'+CORE_METRICS.map(key=>`<option value="${key}">${key==='FG3M'?'Threes':category(key)?.label||key}</option>`).join('')+(!CORE_METRICS.includes(metric)?`<option value="category">Selected: ${esc(category().short)}</option>`:''):'<option value="category">Selected stat</option><option value="unified">All four stats</option>';
 if(select.dataset.presentation!==markup){select.innerHTML=markup;select.dataset.presentation=markup;}
 select.value=recommendationScope==='unified'?'unified':mobileBetting.matches&&CORE_METRICS.includes(metric)?metric:'category';
}
function mobileInfo(r){
 const m=r.recommendation;
 return `<p class="mobile-evidence-price">${r.threshold}+ ${esc(unit(r))} · ${esc(price(r))} · ${esc(tier(r)||'Unrated')}</p>`+(m?.status==='ready'?modelDetails(r)+`<p>Season weighting: ${esc(m.priorSeason)} ${pct(m.priorWeight)} · ${esc(m.currentSeason)} ${pct(m.currentWeight)}. ${esc(m.evidence)} evidence.</p>`:`<p>${!r.playerId?'Model estimate unavailable — identity not verified.':m?.status==='loading'?'Estimates are loading.':'Model evidence is unavailable for this milestone.'} Research sample: ${esc(sample(r.season))}.</p>`)+`<p>Price checked ${r.checkedAt?esc(priceTime(r.checkedAt)):'time unavailable'}${!priceAvailable(r)?' · saved price reference':''}. ${r.historyStale?'Saved NBA history. ':''}${esc(currentText(r))}</p>${pregameMarkup(r)}${r.playerId?`<p><button type="button" class="button-outline" data-profile="${esc(r.playerId)}" data-profile-metric="${esc(r.metric||'PTS')}" data-research-target="${esc(r.threshold)}" data-research-contract="${esc(r.id)}" data-explorer-game="${esc(r.gameId||'')}" data-explorer-book="${esc(r.book||'')}">Open player research</button></p>`:''}`;
}
function renderRanked(){
 if(session().parked){$('points-candidates').innerHTML='';$('points-ranking-note').textContent='';$('points-scan-summary').textContent='';$('points-candidate-count').textContent='0';$('points-candidate-hint').hidden=true;$('points-candidate-controls').hidden=true;parlayLab?.sync();return;}
 renderTargets();renderScopeChooser();
 const rows=ranked();
 const focused=document.activeElement?.dataset.candidate;
 const expanded=new Set([...$('points-candidates').querySelectorAll('details[open]')].map(detail=>detail.dataset.evidence));
 $('points-candidate-count').textContent=rows.length;
 const s=options.getState(),loaded=selectedSuggestionBoards(boards.values(),s);
 const game=(options.getGames()||[]).find(g=>g.id===s.game)||(board?.game?.id===s.game?board.game:null);
 const gameLabel=game?.away?.abbreviation&&game?.home?.abbreviation?game.away.abbreviation+' @ '+game.home.abbreviation:'Selected matchup';
 const pool=recommendationScope==='unified'?suggestionPool():null;
 const waiting=!!s.game&&(pool?pool.loading>0||pool.unknown>0:!board||board.status==='loading');
 const emptyMessage=!s.game?'Choose a matchup to see its suggested legs.':board?.pollLimited?'Some player histories are still processing. Review available markets or retry prices.':waiting?`Loading ${gameLabel} suggestions…`:board?.status==='error'?`Suggestions unavailable for ${gameLabel}. Retry prices.`:`No suggestions match the filters for ${gameLabel}.`;
 const ready=loaded.filter(b=>b.status==='ready'&&b.rows?.length).length,failed=loaded.filter(b=>b.status==='error').length;
 $('points-scan-summary').textContent=!s.game?'Select a matchup':gameLabel+' · '+(pool?coverageText(pool)+' · PTS / REB / AST / 3PM':waiting&&!ready?'Loading prices…':`${ready} game priced${failed?' · unavailable':''}${target?' · '+target+'+ '+category().short:''}`);
 const thinPlayers=new Set(allRows().filter(r=>r.recommendation?.status==='ready'&&!interactiveEvidence(r).supported).map(r=>r.playerId||r.name)).size;
 const pending=allRows().filter(r=>r.recommendation?.status==='loading').length;
 const unavailable=allRows().filter(r=>['unavailable','stale'].includes(r.recommendation?.status)).length;
 const payoutScreen=minLegDecimal>1?`${$('points-price-filter').selectedOptions[0].textContent} · `:'';
 $('points-ranking-note').textContent=(!rows.length&&(waiting||!s.game)?emptyMessage:rows.length?payoutScreen+'Ranks lower estimates with useful payout. At least '+MIN_EFFECTIVE_GAMES+' effective appearances and positive estimated edge required.':'No candidates meet the history, estimated-hit, payout and positive-edge filters. Automatic picks require '+MIN_EFFECTIVE_GAMES+' effective appearances.')+(rows.some(r=>candidateKind(r)==='reference')?' Reference cards use pregame estimates; live totals and saved odds do not update the model.':'')+(thinPlayers?' '+thinPlayers+' players excluded for insufficient history support.':'')+(pending?' NBA season data is still loading.':'')+(unavailable?' Some estimates are unavailable while NBA data cannot refresh.':'');
 setIdentityHTML($('points-candidates'),rows.map(r=>{
  const m=r.recommendation,reference=candidateKind(r)==='reference',label=reference?(isInPlay(r)?'Pregame reference':'Saved-price reference'):m.tier;
  if(mobileBetting.matches)return `<article class="point-candidate compact-candidate" role="listitem"><div class="compact-candidate-body"><h4>${researchLink(r)} <b>${r.threshold}+ ${esc(unit(r))}</b></h4>${pregameMarkup(r)}<p class="compact-candidate-context">${esc(r.gameLabel)} · ${esc(label)} · ${esc(m.evidence)}</p><p class="compact-candidate-numbers"><strong class="candidate-odds"><span>${esc(price(r))}</span></strong><span>Mean <b>${estimate(m.estimatedHit)}</b></span><span>Lower <b>${estimate(m.lower)}</b></span></p></div><button class="button-outline compact-candidate-add" data-candidate="${esc(r.id)}" aria-pressed="${legs.some(l=>l.id===r.id)}" aria-label="${legs.some(l=>l.id===r.id)?'Remove':'Add'} ${esc(r.name)} ${r.threshold}+ ${esc(unit(r))} ${legs.some(l=>l.id===r.id)?'from':'to'} betslip">${legs.some(l=>l.id===r.id)?'✓ Added':'+ Add'}</button><details class="candidate-details compact-candidate-details" data-evidence="${esc(r.id)}" ${expanded.has(r.id)?'open':''}><summary aria-label="Model details for ${esc(r.name)} ${r.threshold}+ ${esc(unit(r))}">Details ⌄</summary>${mobileInfo(r)}${probabilityComparison({decimal:r.decimal,probability:percentProbability(r.recommendation?.estimatedHit),lower:percentProbability(r.recommendation?.lower),upper:percentProbability(r.recommendation?.upper)})}</details></article>`;
  return `<article class="point-candidate" role="listitem"><div><span class="signal-badge ${!reference&&m.tier==='Model edge'?'strong':'review'}">${esc(label)}</span><small>${esc(r.gameLabel)}</small></div><h4>${researchLink(r)} <b>${r.threshold}+ ${esc(unit(r))}</b></h4>${pregameMarkup(r)}<p class="candidate-pricing"><strong class="candidate-odds" title="Decimal ${Number(r.decimal).toFixed(3)} · individual-leg profit ${(100*(r.decimal-1)).toFixed(1)}%"><span>${esc(price(r))}</span></strong><span class="candidate-probabilities">Mean hit <b>${estimate(m.estimatedHit)}</b><br>Lower ${estimate(m.lower)}<br>Break-even ${estimate(r.breakEven)}</span></p><button class="button-outline" data-candidate="${esc(r.id)}" aria-label="${legs.some(l=>l.id===r.id)?'Remove':'Add'} ${esc(r.name)} ${r.threshold}+ ${esc(unit(r))} ${legs.some(l=>l.id===r.id)?'from':'to'} betslip">${legs.some(l=>l.id===r.id)?'✓ Added':'＋ Add leg'}</button><small class="candidate-model">${esc(m.priorSeason)} ${pct(m.priorWeight)} · ${esc(m.currentSeason)} ${pct(m.currentWeight)}<br><b>${esc(m.evidence)} evidence</b> · ${margin(m.edge)} est. margin</small>${currentText(r)?`<small class="candidate-current">${esc(currentText(r))}</small>`:''}<details class="candidate-details" data-evidence="${esc(r.id)}" ${expanded.has(r.id)?'open':''}><summary>Estimate &amp; evidence</summary>${modelDetails(r)}${probabilityComparison({decimal:r.decimal,probability:percentProbability(r.recommendation?.estimatedHit),lower:percentProbability(r.recommendation?.lower),upper:percentProbability(r.recommendation?.upper)})}</details></article>`;
 }).join(''));
 if(!rows.length)$('points-candidates').innerHTML=stateView({kind:!s.game?'empty':board?.pollLimited?'incomplete':waiting?'loading':board?.status==='error'?'failed':'incomplete',title:emptyMessage,reason:'Recommendation filters apply only to suggestions. Every valid offered milestone remains available in Game Props.',actions:[{action:'review-markets',label:'View player milestones'},{action:'show-coverage',label:'View coverage'}]});
 $('points-candidates').querySelectorAll('[data-candidate]').forEach(b=>b.addEventListener('click',()=>{const row=suggestionRows().find(r=>r.id===b.dataset.candidate);if(row)add(row);}));
 bindResearchLinks($('points-candidates'));
 if(focused)$('points-candidates').querySelector(`[data-candidate="${CSS.escape(focused)}"]`)?.focus({preventScroll:true});
 updateCandidateHint();
 mobileSuggestions?.sync();
 parlayLab?.sync();
}
function render(){
 marketCoverage?.sync();
 const state=options.getState();
 const via=state.book==='bet365'?'MoviOdds':currentBook().source.includes('FanLine Wire')?'FanLine Wire':'The Odds API',meter=board?.feedUsage;
 $('points-book-source').textContent='Prices via '+via+(meter?` · ${meter.appRequestsToday}/${meter.appDailyLimit} app requests today`:'');
 $('points-book-source').title=meter?`${meter.providerDailyLimit}/day provider plan; ${meter.reservedForManual} app requests reserved for explicit refreshes. A snapshot is shared by every game and stat. Other uses of the key are not included.`:'';
 renderLiveGame();
 renderCategoryTabs();mobileMarkets?.sync();
 $('points-grid-wrap').setAttribute('aria-busy',String(!board||board.status==='loading'));$('points-timestamp').textContent='';
 renderTargets();
 $('points-history-label').textContent=state.season+' · '+state.type+' history';
 $('points-progress').textContent=(board?.status==='loading'?`NBA histories: ${board.completedPlayers||0} / ${board.totalPlayers||'…'} players`:board?.rows?.length?`${board.rows.length} actual ${bookName()} milestones · ${board.totalPlayers} matched players`:'')+(board?.forecastArchiveWarning?' · '+board.forecastArchiveWarning:'');
 if(session().parked&&(!reviewingSaved()||!board?.rows?.length)){setMarketStatus('');$('points-grid-wrap').setAttribute('aria-busy','false');$('points-grid-wrap').textContent=reviewingSaved()?'No saved prices are available in this category. Your recorded tickets remain in Results.':'';renderRanked();mobileMarkets?.sync();return;}
 if(!state.game){setMarketStatus(`Choose tonight’s matchup to load its ${bookName()} stat milestones.`,true);$('points-grid-wrap').innerHTML='';renderRanked();mobileMarkets?.sync();return;}
 if(!board){setMarketStatus(`Loading ${bookName()} ${category().label.toLowerCase()} X+ prices…`);$('points-grid-wrap').innerHTML=stateView(marketEmptyState({status:'loading'}));renderRanked();mobileMarkets?.sync();return;}
 if(board.status==='error'){setMarketStatus(board.error,true);$('points-grid-wrap').innerHTML=stateView(marketEmptyState(board));renderRanked();mobileMarkets?.sync();return;}
 const rows=(board.rows||[]).map(withPregame);
 const gameStatus=liveGames.get(state.game)?.game?.status??board.game.status;
 const inPlay=isInPlay({startsAt:board.game.startsAt,gameStatus:gameStatus}),current=rows.some(r=>priceAvailable(r));
 if(session().parked)setMarketStatus('');else setMarketStatus(`${board.game.away.abbreviation} @ ${board.game.home.abbreviation} · ${esc(board.source||currentBook().source)} · `+(gameStatus===3?'Final · saved price references.':inPlay?(current?'After tip-off · fresh feed prices. ':'After tip-off · saved price references. ')+(board.warning||'Selections and logging remain available.'):board.warning||'Season-blended estimates · provisional, not calibrated.'),Boolean(board.warning));
 if(!rows.length){$('points-grid-wrap').innerHTML=stateView(marketEmptyState(board));renderRanked();mobileMarkets?.sync();return;}
 const thresholds=category().targets||[...new Set(rows.map(r=>r.threshold))].sort((a,b)=>a-b);
 const shown=target?[Number(target)]:thresholds;
 const players=new Map();rows.forEach(r=>{const id=r.playerId||r.name;if(!players.has(id))players.set(id,[]);players.get(id).push(r);});
 const grouped=[...players.values()].sort((a,b)=>a[0].team.localeCompare(b[0].team)||a[0].name.localeCompare(b[0].name));
 const grid=$('points-grid-wrap'),scrollTop=grid.scrollTop,scrollLeft=grid.scrollLeft;
 const focused=document.activeElement?.closest('#points-grid-wrap button');
 const focusSelector=focused?.dataset.sweat?`[data-sweat="${CSS.escape(focused.dataset.sweat)}"]`:focused?.dataset.point?`[data-point="${CSS.escape(focused.dataset.point)}"]`:focused?.dataset.research?`[data-research="${CSS.escape(focused.dataset.research)}"]`:focused?.dataset.marketInfo?`[data-market-info="${CSS.escape(focused.dataset.marketInfo)}"]`:null;
 const gridMarkup=(board.pollLimited?stateView(marketEmptyState({status:'incomplete'})):'')+`<div class="market-sweat-key"><strong>Sweat Score /100 · Historical</strong><span>Higher = later hits · Tap a score for evidence</span></div><table class="points-grid compact-player-grid"><thead><tr><th><span>PLAYER · LAST 5 ${esc(category().short)}</span><small class="market-recent-order">Oldest → newest</small></th>${shown.map(n=>`<th>${n}+<span class="market-header-unit"> ${esc(category().short)}</span></th>`).join('')}</tr></thead><tbody>${grouped.map(playerRows=>{const first=playerRows[0];return `<tr data-market-player="${esc(String(first.playerId||first.name))}"><td>${marketPlayerCell(first,{unit:unit(first),liveMarkup:playerCurrent(first)})}</td>${shown.map(n=>{const r=playerRows.find(r=>r.threshold===n);if(!r)return '<td class="no-price">—</td>';const status=tier(r),selected=legs.some(l=>l.id===r.id);const info=r.historyStatus==='ready'?sample(r.season):r.historyStatus==='loading'?'Loading history…':status;return `<td><button class="point-price ${candidateKind(r)==='ranked'?(status==='Model edge'?'strong':status==='Review'?'review':''):''} ${selected?'shortlisted':''}" data-point="${esc(r.id)}" aria-label="${esc(`${r.name}, ${n}+ ${category().label.toLowerCase()}, ${price(r)}, ${status||'Unrated'}`)}" ${priceSelectable(r)?'':'disabled'} aria-pressed="${selected}" title="${esc(`${r.name} ${n}+ ${category().label.toLowerCase()}. ${status}. Break-even ${estimate(r.breakEven)}. ${r.recommendation?.estimatedHit!=null?`Blended estimate ${estimate(r.recommendation.estimatedHit)}. ${r.recommendation.evidence} evidence. `:''}Research history ${info}${r.historyStale?' (saved)':''}. ${r.recommendation?.flags?.join('. ')||''}`)}"><span class="mobile-target">${n}+ ${esc(category().short)}</span><strong><span class="price-value">${oddsPresentation(price(r))}</span><span class="price-check">${selected?' ✓':''}</span></strong><span class="market-cell-mark" aria-label="${esc(status||'Unrated')}">${esc(marketEvidenceLabel(status))}</span><small>${!priceAvailable(r)?'Saved · ':isInPlay(r)?'Live · ':''}${esc(info)}</small><span class="mobile-estimate">Est. hit ${esc(estimate(r.recommendation?.estimatedHit))}<small>${esc(r.recommendation?.status==='ready'&&!interactiveEvidence(r).supported?'Insufficient history':(r.recommendation?.evidence||'Unrated')+' evidence')}${r.priceStale||!priceAvailable(r)?' · Saved price':''}</small></span>${currentProgress(r)?`<small class="point-remaining">${esc(currentProgress(r).stale?'Saved: ':'')}${esc(currentProgress(r).progress)}</small>`:''}</button>${sweatPlaceholder(r)}</td>`;}).join('')}</tr>`;}).join('')}</tbody></table>`;
 if(lastGridHTML!==gridMarkup||!grid.querySelector('table')){const beforePrices=new Map([...grid.querySelectorAll('[data-point]')].map(n=>[n.dataset.point,n.querySelector('.price-value')?.textContent]));lastGridHTML=gridMarkup;setIdentityHTML(grid,gridMarkup);for(const n of grid.querySelectorAll('[data-point]'))if(beforePrices.has(n.dataset.point)&&beforePrices.get(n.dataset.point)!==n.querySelector('.price-value')?.textContent){n.classList.add('ux-price-changed');n.title+=' Price updated from the latest received offer.';setTimeout(()=>n.classList.remove('ux-price-changed'),2000);}}

 marketSweat??=setupMarketSweat(grid);marketSweat.sync(rows);
 grid.scrollTop=scrollTop;grid.scrollLeft=scrollLeft;
 if(focusSelector)grid.querySelector(focusSelector)?.focus({preventScroll:true});
 const updates=rows.map(r=>Date.parse(r.updatedAt)).filter(Number.isFinite);
 $('points-timestamp').textContent=updates.length?bookName()+' price changed '+new Date(Math.min(...updates)).toLocaleTimeString('en-CA',{hour:'numeric',minute:'2-digit',timeZone:'America/Toronto'})+' ET · blank cells have no offered price.':'';
 renderRanked();mobileMarkets?.sync();
}
const quoteTerms=()=>({stake:Number($('ticket-stake').value),boost:Number($('ticket-boost').value),funding:$('ticket-funding').value,bonusStakeReturned:$('ticket-bonus-returned').checked});
function renderSlip(){
 syncBoostCap();
 betslipAdvisor?.sync();
 if(quoted.trim()&&!checkExactQuote(quoteMeta,legs,quoteTerms(),{requireFreshPrices:false}).valid)quoteNeedsCheck=true;
 remember();
 parlayLab?.sync();
 renderGoal();
 syncBetLogButton();
 $('points-slip-count').textContent=legs.length;
 let exposure=document.getElementById('slip-shared-exposure');
 if(!exposure){exposure=document.createElement('p');exposure.id='slip-shared-exposure';exposure.className='note';$('points-slip-legs').after(exposure);}
 const counts=new Map();for(const leg of legs){if(!leg.playerId)continue;const k=leg.gameId+'|'+leg.playerId;const item=counts.get(k)||{name:leg.name,n:0};item.n++;counts.set(k,item);}
 const repeated=[...counts.values()].filter(x=>x.n>1);exposure.hidden=!repeated.length;exposure.textContent=repeated.length?repeated.map(x=>x.name+' · '+x.n+' legs').join('; ')+'. These legs share playing-time and availability risk; their outcomes are not independent.':'';

 const statuses=legs.map(leg=>priceStatus(leg)),groups=new Set(legs.map(priceGroup));
 const checkFailed=[...slipPriceErrors].some(id=>groups.has(id)),saved=checkFailed||statuses.some(status=>status!=='current');
 const stamps=legs.map(priceTimestamp).filter(Number.isFinite);
 $('points-slip-refresh').disabled=slipRefreshing||!legs.length||statuses.every(status=>status==='final');
 $('points-slip-refresh').textContent=slipRefreshing?'↻ Checking…':'↻ Refresh odds';
 $('points-slip-updated').textContent=!legs.length?'':slipRefreshing?'Checking prices':checkFailed?'Saved odds':statuses.includes('unavailable')?'Some unavailable':statuses.every(status=>status==='final')?'Final · saved odds':saved?'Saved odds':stamps.length?'Checked '+priceTime(Math.min(...stamps)):'';
 const slipMarkup=legs.map((r,i)=>slipLegMarkup(r,{unit:unit(r),status:statuses[i],live:isInPlay(r),progress:currentText(r)})).join('')||`<p class="points-empty">Click a ${esc(bookName())} price to build your shortlist.</p>`;
 const slipRoot=$('points-slip-legs');if(lastSlipHTML!==slipMarkup){const priorIds=new Set([...slipRoot.querySelectorAll('[data-remove]')].map(n=>n.dataset.remove));lastSlipHTML=slipMarkup;setIdentityHTML(slipRoot,slipMarkup);slipRoot.querySelectorAll('[data-remove]').forEach(n=>{if(!priorIds.has(n.dataset.remove))n.closest('.point-slip-leg').classList.add('ux-row-added');});}
 $('points-slip-legs').querySelectorAll('[data-remove]').forEach(b=>b.onclick=()=>{legs=legs.filter(l=>l.id!==b.dataset.remove);quoted='';quoteNeedsCheck=false;quoteMeta=null;$('ticket-quote').value='';remember();render();renderSlip();const next=$('points-slip-legs').querySelector('[data-remove]')||document.querySelector('.md-slip-empty button');next?.focus({preventScroll:true});options.notify('Selection removed. '+legs.length+' remaining.');});
 bindResearchLinks($('points-slip-legs'));
 $('points-ticket-price').textContent='—';$('points-ticket-return').textContent='—';
 $('points-ticket-calculation').textContent='';
 $('points-ticket-calculation').hidden=true;
 $('ticket-calculation-details').hidden=true;
 $('points-ticket-boost').hidden=true;
 $('points-ticket-boost').textContent='';
 $('ticket-boost').removeAttribute('aria-invalid');
 const sameGame=new Set(legs.map(l=>l.gameId)).size<legs.length;
 $('ticket-quote-label').textContent=sameGame?`${bookName()} SGP / SGP+ · American`:`${bookName()} quote · American`;
 document.querySelector('.ticket-quote-options > summary').textContent=quoted.trim()?bookName()+' quote: '+quoted.trim():'Use a '+bookName()+' ticket quote';
 $('points-ticket-price-label').textContent=saved?'Saved-price estimate':legs.length===1?'Leg odds':sameGame?'Estimated odds':'Calculated odds';
 const bonus=$('ticket-funding').value==='bonus';$('ticket-bonus-terms').hidden=!bonus;$('ticket-stake-label').textContent=bonus?'Free-bet amount · CAD':'Stake · CAD';
 $('points-ticket-return-label').textContent=sameGame||saved?'Est. total return':'Total return';
 $('points-ticket-note').textContent=legs.length?sameGame?`Assumes independent legs. Same-game correlation can change ${bookName()}’s final price. Enter its quote to override this estimate.`:'Calculated from the individual decimal prices. Total return includes the stake.':'Select player prices to calculate your parlay.';
 if(!legs.length)return;
 try{
  const result=parlayPrice(legs,quoted);
  const boostInput=$('ticket-boost');
  let boosted;
  try{
   if(boostInput.validity.badInput)throw new Error('Enter a numeric profit boost percentage.');
   boosted=applyProfitBoost(result.decimal,boostInput.value);
  }catch(error){boostInput.setAttribute('aria-invalid','true');throw error;}
  const boost=Number(boostInput.value);
  $('points-ticket-price').textContent=formatAmerican(americanOdds(boosted));
  $('points-ticket-calculation').hidden=false;
  $('ticket-calculation-details').hidden=false;
  $('points-ticket-calculation').textContent=(result.source==='quote'?'Entered quote':legs.length>1?`Product of ${legs.length} decimal prices`:'Decimal price')+': '+result.decimal.toFixed(4);
  const stake=Number($('ticket-stake').value);
  const validStake=Number.isFinite(stake)&&stake>0&&stake<=10000;
  const money=value=>new Intl.NumberFormat('en-CA',{style:'currency',currency:'CAD'}).format(value);
  if(validStake)$('points-ticket-return').textContent=money(cashWinnings(result.decimal,{stake,boost,funding:$('ticket-funding').value,bonusStakeReturned:$('ticket-bonus-returned').checked}));
  if(result.source==='quote'){
   $('points-ticket-price-label').textContent='Entered quote';
   $('points-ticket-return-label').textContent='Total return';
   $('points-ticket-note').textContent='Return uses your entered full-ticket quote and includes the stake. Clear the quote to use the calculated price.';
   if(quoteNeedsCheck)$('points-ticket-note').textContent+=' Quote is stale or its selections, prices or funding terms changed; check and re-enter it.';
  }
  if(boost>0){
   const estimate=result.source!=='quote'&&(sameGame||saved);
   $('points-ticket-price-label').textContent=estimate?'Boosted est. odds':result.source==='quote'?'Boosted quote':'Boosted odds';
   $('points-ticket-return-label').textContent=estimate?'Boosted est. return':result.source==='quote'?'Boosted quoted return':'Boosted return';
   $('points-ticket-boost').hidden=false;
   $('points-ticket-boost').textContent=`Base ${formatAmerican(americanOdds(result.decimal))} · ${boost}% boost`+(validStake?` adds ${money(stake*(result.decimal-1)*boost/100)} profit`:'');
  }
  if(bonus){$('points-ticket-return-label').textContent=result.source==='quote'?'Cash winnings':'Est. cash winnings';$('points-ticket-note').textContent=($('ticket-bonus-returned').checked?'Free-bet stake returned as cash under the selected offer terms.':'Free-bet stake is excluded from cash winnings.')+' No cash stake is deducted. '+(result.source==='quote'?'Uses your exact ticket quote.':'Individual-price estimate; the sportsbook’s same-game quote can differ.');}
  if(bonus&&quoteNeedsCheck&&result.source==='quote')$('points-ticket-note').textContent+=' Quote is stale or its selections, prices or funding terms changed; check and re-enter it.';
  if(result.source==='quote'&&quoteNeedsCheck){$('points-ticket-price-label').textContent='Saved quote · recheck';$('points-ticket-return-label').textContent='Saved quoted return';}
  if(boostCapMeta)$('points-ticket-note').textContent+=` Promotion: ${boostCapMeta.percent}% profit boost, bonus capped at $${boostCapMeta.cap}. The displayed percentage is the effective boost for this ticket price; confirm eligibility at the book.`;
  if(statuses.includes('final'))$('points-ticket-note').textContent+=' Final-game prices are saved references.';
  else if(legs.some(r=>isInPlay(r))&&saved)$('points-ticket-note').textContent+=` Saved prices remain selectable after tip-off; use your ${bookName()} quote for the actual ticket return.`;
  else if(statuses.includes('unavailable'))$('points-ticket-note').textContent+=' Some selections are not currently offered; their saved odds are used.';
  else if(saved)$('points-ticket-note').textContent+=slipRefreshing?' Using saved odds while checking the latest prices.':' Using saved odds because the latest prices could not be confirmed.';
 }catch(error){$('points-ticket-note').textContent=error.message;}
}
async function pollCurrent(version,refresh=false){
 if(version!==generation||!options.getState().game||session().mode==='loading'||session().parked&&!reviewingSaved())return;
 if(document.visibilityState==='hidden'){pollTimer=setTimeout(()=>pollCurrent(version,refresh),5000);return;}
 const state={...options.getState()},requestKey=key;
 const measured=startMeasure('market-loading');let outcome='ready';
 boardController?.abort();const controller=new AbortController();boardController=controller;
 try{
  const params=new URLSearchParams({game:state.game,season:state.season,type:state.type,priority:state.player,metric:state.prop,book:state.book});if(refresh)params.set('refresh','1');
  const response=await fetch('/api/prop-board?'+params,{signal:AbortSignal.any([controller.signal,AbortSignal.timeout(15000)])});const data=await response.json();
  if(!response.ok)throw new Error(data.error||'The sportsbook board could not load.');if(version!==generation)return;
  cacheBoard(requestKey,data);render();
  if(data.status==='loading'&&!session().parked){boardPollStarted||=Date.now();boardPollCount++;if(boardPollCount<12&&Date.now()-boardPollStarted<45000)pollTimer=setTimeout(()=>pollCurrent(version),Math.min(5000,1200+boardPollCount*300));else{board={...board,status:'incomplete',pollLimited:true};render();setMarketStatus('Market histories are still processing. Automatic collection continues; retry this view when ready.',true);$('points-grid-wrap').setAttribute('aria-busy','false');}}else{boardPollStarted=0;boardPollCount=0;}
 }catch(error){outcome=error.name==='AbortError'?'cancelled':'failed';if(error.name!=='AbortError'&&version===generation){board={status:'error',error:error.message};render();}}
 finally{measured(version===generation?outcome:'superseded');}
}
export function syncPoints({preferCache=false}={}){
 if(!options)return;
 const state=options.getState();
 if(!currentBook().categories.some(c=>c.metric===state.prop)){const fallback=currentBook().categories[0].metric;options.notify('This sportsbook does not support the saved statistical category. Showing '+fallback+'; your matchup is unchanged.');rememberContext({prop:fallback,target:''});options.onCategory(fallback);return;}
 if(activeBook!==state.book){remember();loadBookDraft(state.book);target='';boardRefreshAttempt=0;}
 if(scanning&&(scanContext!==scanIdentity()||(scanMetrics.length===1&&scanMetrics[0]!==state.prop))){scanGeneration++;scanning=false;$('points-scan').textContent='Scan tonight';}
 $('points-book').value=state.book;
 $('points-book-eyebrow').textContent=bookName().toUpperCase()+' · NBA';
 $('slip-book-label').textContent=bookName().toUpperCase()+' · YOUR TICKET';
 $('points-book-source').textContent='Prices via '+(state.book==='bet365'?'MoviOdds':currentBook().source.includes('FanLine Wire')?'FanLine Wire':'The Odds API');
 if(!scanning)$('points-scan').disabled=!(options.getGames()||[]).some(g=>g.status!==3);
 const next=[state.game,state.season,state.type,state.prop,state.book].join('|');
 const lifecycle=session();if(lifecycle.mode==='loading'){generation++;boardController?.abort();clearTimeout(pollTimer);key='';board=null;render();renderSlip();return;}if(lifecycle.parked&&!reviewingSaved()||lifecycle.mode==='rollover'||lifecycle.mode==='off-day'){if(key!==next||board?.status!=='closed'){generation++;boardController?.abort();clearTimeout(pollTimer);}key=next;board=boards.get(next)||{status:'closed',rows:[]};render();renderSlip();return;}
 void refreshLiveStats();
 if(next===key){parlayLab?.sync();return;}

 if(key&&key.split('|')[3]!==state.prop){target='';$('points-target').value='';}
 boardController?.abort();$('points-candidates').scrollLeft=0;
 key=next;generation++;boardPollStarted=0;boardPollCount=0;clearTimeout(pollTimer);board=boards.get(key)||null;render();renderSlip();
 if(state.game&&!(preferCache&&board?.status==='ready'&&board.rows?.length&&!board.warning&&board.rows.every(row=>priceAvailable(row)&&!priceRefreshDue(row))))void pollCurrent(generation);
}
async function scanTonight(metrics=recommendationScope==='unified'?CORE_METRICS:[options.getState().prop]){
 if(scanning){await scanPromise;if(metrics.length===4&&!unifiedPool().complete)return scanTonight(metrics);return;}
 const state={...options.getState()},games=options.getGames()||[];
 if(!games.some(g=>g.status!==3)){options.notify('There are no unfinished NBA games to scan.');return;}
 const version=++scanGeneration;scanContext=scanIdentity();scanMetrics=[...metrics];scanning=true;$('points-scan').disabled=true;
 scanPromise=scanMarkets({games,metrics,isCancelled:()=>version!==scanGeneration,
  fetchBoard:async({game,metric})=>{
   const response=await fetch('/api/prop-board?'+new URLSearchParams({game:game.id,season:state.season,type:state.type,metric,book:state.book}),{signal:AbortSignal.timeout(25000)});
   const data=await response.json();if(!response.ok)throw new Error(data.error||'Market unavailable');return data;
  },
  onBoard:({game,metric},data)=>{
   const cacheKey=[game.id,state.season,state.type,metric,state.book].join('|');
   cacheBoard(cacheKey,data.game?data:{...data,game,season:state.season,seasonType:state.type,metric,book:state.book});
   if(cacheKey===key)render();else renderRanked();
  },
  onProgress:({completed,failed,total})=>{$('points-scan').textContent=`Scanning ${completed}/${total}${failed?' · '+failed+' failed':''}`;}
 });
 try{
  const result=await scanPromise;if(version!==scanGeneration)return;
  options.notify(`${result.complete?'Scan complete':'Scan incomplete'} · checked ${result.completed}/${result.total} markets${result.failed?' · '+result.failed+' unavailable or timed out':''}.`);
 }catch(error){if(version===scanGeneration)options.notify('Scan incomplete. '+error.message);}
 finally{if(version===scanGeneration){scanning=false;$('points-scan').disabled=false;$('points-scan').textContent='Scan tonight';renderRanked();}}
}
function clearSlip(){
 legs=[];quoted='';quoteNeedsCheck=false;quoteMeta=null;boostCapMeta=null;
 $('ticket-quote').value='';$('ticket-boost').value='0';
 remember();render();renderSlip();
}
export function setupPoints(config){
 options=config;
 startPregame(()=>{render();renderSlip();});
 marketCoverage=setupMarketCoverage({getState:config.getState,getBoards:()=>boards.values(),getSession:session});
 try{
  const saved=localStorage.getItem('courtside-suggestion-min-decimal-v1');
  if([...$('points-price-filter').options].some(option=>option.value===saved))minLegDecimal=Number(saved);
 }catch{}
 try{if(localStorage.getItem('courtside-recommendation-scope-v1')==='unified')recommendationScope='unified';}catch{}
 $('points-scope').value=recommendationScope;
 $('points-price-filter').value=String(minLegDecimal);
 try{const saved=JSON.parse(localStorage.getItem('courtside-book-drafts-v1')||'{}');if(saved&&typeof saved==='object'&&!Array.isArray(saved))drafts=saved;}catch{}
 loadBookDraft(options.getState().book);
 const workspaceFilters=readContext().value;format=workspaceFilters.format||format;target=workspaceFilters.target||'';minHit=Number(workspaceFilters.hit||minHit);recommendationScope=workspaceFilters.scope||recommendationScope;minLegDecimal=Number(workspaceFilters.price||minLegDecimal);$('points-format').value=format;$('points-hit-filter').value=String(minHit);$('points-scope').value=recommendationScope;$('points-price-filter').value=String(minLegDecimal);
 const saveFilters=()=>rememberContext({format,target,hit:String(minHit),scope:recommendationScope,price:String(minLegDecimal)});for(const id of ['points-format','points-target','points-hit-filter','points-scope','points-price-filter'])$(id).addEventListener('change',()=>queueMicrotask(saveFilters));
 setupBetLog({notify:options.notify,onLogged:clearSlip,onBetsChange:options.onBetsChange,getDraft:()=>{
  if(!legs.length)throw new Error('Choose at least one leg to log.');
  const stake=Number($('ticket-stake').value),boostInput=$('ticket-boost');
  if(!$('ticket-stake').validity.valid||!Number.isFinite(stake)||stake<=0||stake>10000)throw new Error('Enter a valid stake before logging.');
  if(boostInput.validity.badInput)throw new Error('Enter a valid boost percentage.');
  applyProfitBoost(parlayPrice(legs,quoted).decimal,boostInput.value);
  return {legs:legs.map(leg=>({...Object.fromEntries(['id','gameId','playerId','name','gameLabel','startsAt','metric','threshold','american','book','checkedAt','updatedAt'].map(field=>[field,leg[field]])),...(leg.book==='bet365'?{decimal:leg.decimal}:{})})),stake,boostPercent:Number(boostInput.value),quotedAmerican:quoted.trim(),quoteObservation:quoted.trim()&&quoteMeta?{...quoteMeta,needsCheck:quoteNeedsCheck}:null,funding:$('ticket-funding').value,bonusStakeReturned:$('ticket-bonus-returned').checked};
 }});
 new ResizeObserver(updateCandidateHint).observe($('points-candidates'));
 $('points-candidates').addEventListener('scroll',updateCandidateNavigation,{passive:true});
 $('points-candidates-previous').addEventListener('click',()=>scrollCandidates(-1));
 $('points-candidates-next').addEventListener('click',()=>scrollCandidates(1));
 document.fonts?.ready.then(fitCandidateOdds);
 $('points-scan').disabled=true;
 $('points-categories').innerHTML=options.categories.map(c=>{
  const label=['PRA','PR','PA','RA'].includes(c.metric)?c.metric:c.metric==='FG3M'?'Threes':c.label;
  return `<button type="button" role="tab" class="prop-tab" id="prop-tab-${esc(c.metric)}" data-category="${esc(c.metric)}" aria-controls="points-results" aria-selected="false" tabindex="-1" title="${esc(c.label)}">${esc(label)}</button>`;
 }).join('');
 renderCategoryTabs();
 remember();
 $('points-grid-wrap').addEventListener('click',event=>{
  const button=event.target.closest('button');if(!button||button.disabled)return;
  if(button.dataset.point){const row=board?.rows?.find(r=>r.id===button.dataset.point);if(row)add(row);}
  else if(button.dataset.research)options.onResearch(button.dataset.research,options.getState().prop);
 });
 $('points-book').addEventListener('change',()=>options.onBook($('points-book').value));
 $('points-book').disabled=false;
 $('points-categories').querySelectorAll('[role="tab"]').forEach(button=>button.addEventListener('click',()=>{
  if(button.dataset.category!==options.getState().prop)options.onCategory(button.dataset.category);
  renderCategoryTabs();
 }));
 $('points-categories').addEventListener('keydown',event=>{
  const button=event.target.closest('[role="tab"]');
  if(!button||!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
  event.preventDefault();
  const buttons=[...$('points-categories').querySelectorAll('[role="tab"]')],index=buttons.indexOf(button);
  const next=event.key==='Home'?0:event.key==='End'?buttons.length-1:(index+(event.key==='ArrowRight'?1:-1)+buttons.length)%buttons.length;
  buttons.forEach((tab,i)=>tab.tabIndex=i===next?0:-1);
  buttons[next].focus();
 });
 $('points-refresh').addEventListener('click',()=>{if(!options.getState().game||session().parked)return;generation++;boardPollStarted=0;boardPollCount=0;clearTimeout(pollTimer);board=null;render();void pollCurrent(generation,true);});
 $('live-refresh').addEventListener('click',()=>void refreshLiveStats(true));
 $('points-format').addEventListener('change',()=>{format=$('points-format').value;render();});
 $('points-target').addEventListener('change',()=>{target=$('points-target').value;render();});
 $('points-scan').addEventListener('click',()=>void scanTonight());
 $('points-scope').addEventListener('change',()=>{const value=$('points-scope').value;recommendationScope=value==='unified'?'unified':'category';try{localStorage.setItem('courtside-recommendation-scope-v1',recommendationScope);}catch{}if(CORE_METRICS.includes(value)&&value!==options.getState().prop)options.onCategory(value,true);renderRanked();mobileSuggestions?.sync();});
 $('points-hit-filter').addEventListener('change',()=>{minHit=Number($('points-hit-filter').value);renderRanked();});
 $('points-price-filter').addEventListener('change',()=>{minLegDecimal=Number($('points-price-filter').value);try{localStorage.setItem('courtside-suggestion-min-decimal-v1',String(minLegDecimal));}catch{}renderRanked();});
 $('points-slip-clear').addEventListener('click',clearSlip);
 $('points-slip-refresh').addEventListener('click',()=>void refreshSlipPrices(true));
 $('ticket-quote').addEventListener('input',()=>{quoted=$('ticket-quote').value;quoteNeedsCheck=false;syncBoostCap();try{quoteMeta=quoted.trim()?quoteSnapshot(legs,quoted,quoteTerms()):null;}catch{quoteMeta=null;}renderSlip();shadow?.captureQuote();});
 for(const id of ['ticket-stake','ticket-boost','ticket-goal-return','ticket-goal-legs','ticket-funding','ticket-bonus-returned'])$(id).addEventListener('input',()=>{if(id==='ticket-boost')boostCapMeta=null;renderSlip();renderRanked();if(quoted.trim()&&['ticket-stake','ticket-boost','ticket-funding','ticket-bonus-returned'].includes(id))shadow?.quoteSettingsChanged();});
 mobileSuggestions=setupMobileSuggestions();
 mobileMarkets=setupMobileMarkets({getState:options.getState,getCategories:()=>currentBook().categories,getRows:()=>board?.rows||[],available:priceAvailable,price,unit,info:r=>mobileInfo(r)+probabilityComparison({decimal:r.decimal,probability:percentProbability(r.recommendation?.estimatedHit),lower:percentProbability(r.recommendation?.lower),upper:percentProbability(r.recommendation?.upper)}),
  getBoard:metric=>{const s=options.getState();return metric===s.prop?board:boards.get([s.game,s.season,s.type,metric,s.book].join('|'));},getSession:session,infoDefault:rows=>rows.find(row=>legs.some(l=>l.id===row.id))?.id||rows.find(row=>row.threshold===Number(target))?.id,
  onOpen:metric=>{if(session().parked&&!reviewingSaved())return;if(metric!==options.getState().prop)options.onCategory(metric,true);else if(!board||board.status==='error'){generation++;clearTimeout(pollTimer);board=null;render();void pollCurrent(generation);}else if(board.status==='ready'&&board.rows?.some(row=>priceRefreshDue(row))){void pollCurrent(generation);}else render();},onResponsive:()=>render()});
 document.addEventListener('courtside:market-session',()=>{if(session().parked&&reviewingSaved())key='';syncPoints({preferCache:true});});
 window.addEventListener('popstate',()=>queueMicrotask(()=>mobileMarkets.restoreFromHistory()));
 render();
 setInterval(()=>{if(document.visibilityState!=='visible')return;render();renderSlip();maybeRefreshSlip();maybeRefreshBoard();},60000);
 setInterval(()=>void refreshLiveStats(),30000);
 document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible'){maybeRefreshSlip();void refreshLiveStats();}});
 window.addEventListener('focus',()=>{maybeRefreshSlip();void refreshLiveStats();});
 betslipAdvisor=setupDeferredAdvisor({getMinHit:()=>minHit,getSlip:()=>({legs,quoted,quoteMeta,quoteNeedsCheck,stake:$('ticket-stake').value,boost:$('ticket-boost').value,returnGoal:$('ticket-goal-return').value,legGoal:$('ticket-goal-legs').value,funding:$('ticket-funding').value,bonusStakeReturned:$('ticket-bonus-returned').checked}),notify:options.notify,
  apply:(selected,settings)=>{
   boostCapMeta=null;
   assertSGP(selected,{book:activeBook,gameId:settings.goal?selected[0].gameId:settings.gameId||selected[0].gameId,legCount:settings.legCount});
   const next=replaceTicketSelections({legs,quoted,quoteNeedsCheck},selected);legs=next.legs;quoted='';quoteMeta=null;quoteNeedsCheck=false;$('ticket-quote').value='';
   $('ticket-boost').value=settings.boost;$('ticket-goal-return').value=settings.returnGoal;$('ticket-goal-legs').value=settings.legCount;
   remember();render();renderSlip();
  }
 });
 setupPricingCapture({getSnapshot:()=>({book:activeBook,legs,quoted,quoteNeedsCheck,terms:{...quoteTerms(),...(boostCapMeta?{boost:boostCapMeta.percent,bonusCap:boostCapMeta.cap}:{})}})});
 shadow=setupShadow({getState:options.getState,getPool:()=>unifiedPool(),getSlip:()=>({legs,quoted,quoteNeedsCheck,quoteMeta,stake:$('ticket-stake').value,boost:$('ticket-boost').value,returnGoal:$('ticket-goal-return').value,funding:$('ticket-funding').value})});
 const copyPlayground=(selected,params)=>{
   boostCapMeta=null;
   assertSGP(selected,{book:options.getState().book,gameId:params.gameId,legCount:params.legCount,lockedLegs:params.lockedLegs||[]});
   const changed=ticketIdentity(legs)!==ticketIdentity(selected),hadQuote=quoted.trim();
   const nextDraft=replaceTicketSelections({legs,quoted,quoteNeedsCheck},selected);
   ({legs,quoted,quoteNeedsCheck}=nextDraft);if(Object.hasOwn(params,'actualQuote')){if(params.actualQuote)parlayPrice(legs,String(params.actualQuote));quoted=String(params.actualQuote||'');quoteNeedsCheck=false;quoteMeta=params.actualQuoteMeta||null;}$('ticket-quote').value=quoted;
   $('ticket-funding').value=params.funding||'cash';$('ticket-bonus-returned').checked=!!params.bonusStakeReturned;
   $('ticket-stake').value=params.stake;$('ticket-boost').value=params.boost;
   $('ticket-goal-return').value=params.returnGoal;$('ticket-goal-legs').value=params.legCount;
   boostCapMeta=params.bonusCap==null?null:{cap:params.bonusCap,percent:params.boost,ticketId:ticketIdentity(legs)};
   remember();render();renderSlip();
   options.notify(changed&&hadQuote?'Combination copied. Previous sportsbook quote cleared because the selections changed.':'Combination copied to your slip. Review the sportsbook’s final quote.');
  };
 const labConfig={beginResearch:shadow.beginResearch,researchSampleLimit:shadow.researchSampleLimit,archiveResearch:shadow.archiveResearch,getState:options.getState,getGames:options.getGames,getPool:()=>unifiedPool(),getMinDecimal:()=>minLegDecimal,
  getPriceLabel:()=>$('points-price-filter').selectedOptions[0].textContent,onBook:options.onBook,notify:options.notify,scanAll:()=>scanTonight(CORE_METRICS),
  getSlip:()=>({legs,quoted,quoteNeedsCheck,quoteMeta,stake:$('ticket-stake').value,boost:$('ticket-boost').value,returnGoal:$('ticket-goal-return').value,legGoal:$('ticket-goal-legs').value,funding:$('ticket-funding').value,bonusStakeReturned:$('ticket-bonus-returned').checked}),
  copyToSlip:copyPlayground
 };
 parlayLab=deferredFeature($('parlay-lab'),async()=>{const [m]=await Promise.all([import('./automatic-lab.js'),loadStyle('/automatic-lab.css')]);return m.setupParlayLab(labConfig);},{placeholder:$('automatic-lab')});
 const playgroundConfig={getState:options.getState,getSlip:()=>({legs,quoted,quoteNeedsCheck,quoteMeta,stake:$('ticket-stake').value,boost:$('ticket-boost').value,returnGoal:$('ticket-goal-return').value,funding:$('ticket-funding').value,bonusStakeReturned:$('ticket-bonus-returned').checked}),copyToSlip:copyPlayground};
 const playgroundButton=document.createElement('button');playgroundButton.type='button';playgroundButton.className='button-outline pg-open';playgroundButton.textContent='What-if Playground';document.querySelector('.points-actions').append(playgroundButton);
 playgroundButton.onclick=async()=>{playgroundButton.disabled=true;try{const [m]=await Promise.all([import('./sgp-playground.js'),loadStyle('/sgp-playground.css')]);const f=m.setupPlayground({...playgroundConfig,openButton:playgroundButton});f.open();}catch(e){options.notify('Playground could not load: '+e.message);}finally{playgroundButton.disabled=false;}};
 renderSlip();
 setTimeout(maybeRefreshSlip,0);
}

// Explicit boost-carousel copy; same slip primitive and original payout math.
function syncBoostCap(){
 if(!boostCapMeta)return;
 if(ticketIdentity(legs)!==boostCapMeta.ticketId||$('ticket-funding').value!=='cash'){boostCapMeta=null;$('ticket-boost').value='0';return;}
 try{const profit=Number($('ticket-stake').value)*(parlayPrice(legs,quoted).decimal-1);if(profit>0)$('ticket-boost').value=String(Math.min(boostCapMeta.percent,boostCapMeta.cap/profit*100));}catch{}
}
export function copyBoostToSlip(selected,p){
 assertSGP(selected,{book:activeBook,gameId:selected[0]?.gameId,legCount:selected.length});
 const next=replaceTicketSelections({legs,quoted,quoteNeedsCheck},selected);legs=next.legs;quoted='';quoteMeta=null;quoteNeedsCheck=false;$('ticket-quote').value='';
 $('ticket-funding').value='cash';$('ticket-bonus-returned').checked=false;
 $('ticket-stake').value=p.stake;$('ticket-boost').value=p.boostPercent;$('ticket-goal-return').value=p.returnGoal;$('ticket-goal-legs').value=selected.length;
 boostCapMeta=p.bonusCap==null?null:{cap:p.bonusCap,percent:p.boostPercent,ticketId:ticketIdentity(legs)};
 remember();render();renderSlip();
}

// The parent controller re-reads the authoritative offer before an explicit research action.
// Never trust an iframe-supplied row or use a research estimate to choose a selection.
let researchActionBusy=false;
document.addEventListener('courtside:research-select',async event=>{
 const request=event.detail;if(!request||typeof request.reply!=='function')return;
 if(!options?.getState){request.reply({ok:false,error:'Odds are still loading. Reopen research when the grid is ready.'});return;}
 if(researchActionBusy){request.reply({ok:false,error:'A slip change is already being checked.'});return;}
 researchActionBusy=true;
 const originalBook=activeBook,stamp=researchSelectionStamp(legs),state={...options.getState()};
 try{
  const {game,book,metric,id,replaceId,american,decimal}=request;
  if(!/^\d{10}$/.test(game)||book!==originalBook||!CORE_METRICS.includes(metric)||typeof id!=='string'||id.length>120)throw Error('Reopen this leg from the current sportsbook.');
  const response=await fetch('/api/prop-board?'+new URLSearchParams({game,book,metric,season:state.season,type:state.type}),{signal:AbortSignal.timeout(15000)});
  const data=await response.json();
  if(!response.ok||data.refreshError||data.game?.id!==game||data.book!==book||data.metric!==metric||!['ready','partial'].includes(data.status))throw Error('Current prices are not ready. Your slip has not changed.');
  if(!request.isCurrent?.()||activeBook!==originalBook||researchSelectionStamp(legs)!==stamp)throw Error('Your slip changed during this check. Reopen research to continue.');
  const row=(data.rows||[]).find(r=>r.id===id&&r.metric===metric);
  if(!row||![row.american,row.decimal,american,decimal].every(v=>typeof v==='number'&&Number.isFinite(v))||row.american!==american||Math.abs(row.decimal-decimal)>1e-9)throw Error('The price changed. Refresh this research view and review the new price.');
  const current=withPregame({...row,startsAt:data.game?.startsAt,gameStatus:data.game?.status,gameLabel:row.gameLabel||[data.game?.away?.abbreviation,data.game?.home?.abbreviation].join(' @ ')});
  const next=applyResearchSelection({legs,book:originalBook,gameId:game,game:data.game,replaceId,row:current});
  legs=next;quoted='';quoteMeta=null;quoteNeedsCheck=false;$('ticket-quote').value='';remember();render();renderSlip();
  const message=replaceId?'Leg replaced. The previous full-ticket quote was cleared.':'Leg added to My Slip.';
  options.notify(message);request.reply({ok:true,message});
 }catch(error){request.reply({ok:false,error:error.message||'Could not verify the selection. Your slip is unchanged.'});}
 finally{researchActionBusy=false;}
});
