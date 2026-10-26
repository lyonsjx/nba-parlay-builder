import {requestJSON} from './workflow-client.mjs';
import {setupReconciliation} from './reconciliation.js';
import {explorerURL} from './player-explorer.mjs';
import {betLogRequest} from './bet-log-request.mjs';
import {accountingSummaryHTML} from './bet-accounting.mjs';
import {playerIdentity,matchupLabel,milestoneLabel,setIdentityHTML} from './sports-identity.mjs';
import {americanOdds,formatAmerican} from './points-math.mjs';
const $=id=>document.getElementById(id);
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money=value=>new Intl.NumberFormat('en-CA',{style:'currency',currency:'CAD'}).format(value);
const date=value=>new Date(value).toLocaleString('en-CA',{month:'short',day:'numeric',hour:'numeric',minute:'2-digit',timeZone:'America/Toronto'})+' ET';
const bookLabel=bet=>(bet.book||bet.legs?.[0]?.book)==='bet365'?'bet365':'FanDuel';
const label=status=>({pending:'Pending',won:'Won',lost:'Lost',review:'Needs review',void:'Void',refunded:'Refunded',cashout:'Cashed out',unverified:'Not checked'}[status]||status);
const loggedDate=bet=>bet.placedOn?new Date(bet.placedOn+'T12:00:00Z').toLocaleDateString('en-CA',{month:'short',day:'numeric',year:'numeric',timeZone:'UTC'})+' · backdated':date(bet.createdAt);
const legPrice=leg=>leg.american==null?'Individual odds not recorded':formatAmerican(leg.american);
let config=null,bets=[],checking=false,saving=false,loaded=false,loadVersion=0,pollTimer=null,lastSaveError='';
let loggedByBook={},duplicatePending=null;
const draftBook=draft=>draft.legs?.[0]?.book||'fanduel';
try{
 const saved=JSON.parse(sessionStorage.getItem('courtside-bet-log-requests-v2')||'null');
 if(saved&&typeof saved==='object'&&!Array.isArray(saved))loggedByBook=saved;
 else{
  const legacy=JSON.parse(sessionStorage.getItem('courtside-bet-log-request')||'null');
  if(legacy)loggedByBook[draftBook(legacy.draft||{})]=legacy;
 }
}catch{}
function remember(){try{sessionStorage.setItem('courtside-bet-log-requests-v2',JSON.stringify(loggedByBook));}catch{}}
function ticketKey(draft){return JSON.stringify({...draft,legs:draft.legs.map(({checkedAt,updatedAt,...leg})=>leg)});}
async function api(url,data){return requestJSON(url,{data});}
export function syncBetLogButton(){
 if(!config)return;
 let fingerprint='',entry=null,draftError='';
 try{const draft=config.getDraft();fingerprint=ticketKey(draft);entry=loggedByBook[draftBook(draft)];}catch(error){draftError=error.message;}
 const logged=!!fingerprint&&entry?.fingerprint===fingerprint&&!!entry.betId;
 $('bet-log-save').disabled=saving||!fingerprint;$('bet-log-save').title=saving?'Saving this ticket; duplicate submission is blocked.':draftError||'Record this reviewed ticket in your journal. No wager is placed.';$('bet-log-save').setAttribute('aria-describedby','bet-log-save-note');
 $('bet-log-save').textContent=saving?'Saving…':logged?'Review logged bet':'Log this bet';
 $('bet-log-save-note').textContent=logged?'This ticket was already logged. Review it before recording another.':saving?'Saving your ticket…':lastSaveError||draftError;
}
function render(){
 const active=bets.filter(b=>!b.archived);
 $('bet-log-count').textContent=active.length;
 $('bet-log-summary').innerHTML=accountingSummaryHTML(bets,{money,escape:esc});
 // Schedule badges need the records, but a closed journal needs no ticket DOM.
 if(!$('bet-log-dialog').open)return;
 const filter=$('bet-log-filter').value;
 const shown=bets.filter(b=>filter==='archived'?b.archived:!b.archived&&(filter==='all'||b.settlement.status===filter));
 $('bet-log-check').disabled=checking||!active.some(b=>!b.settlement.manual);
 $('bet-log-check').textContent=checking?'Checking NBA…':'↻ Check results';
 // A background refresh must not erase an in-progress bookmaker adjustment.
 if(document.activeElement?.closest('[data-settle]'))return;
 const previous=new Map([...$('bet-log-list').querySelectorAll('[data-leg-details]')].map(e=>[e.dataset.legDetails,e.open]));
 setIdentityHTML($('bet-log-list'),shown.map(b=>{
  const r=b.settlement,a=b.accounting,confirmed=a?.confirmed===true,estimated=b.priceSource!=='quote'&&!r.manual;
  const open=previous.has(b.id)?previous.get(b.id):['pending','review'].includes(r.status);
  const results=new Map(r.legs.map(leg=>[leg.id,leg]));
  const net=a?.comparisonNetCents,returned=a?.comparisonReturnedCents==null?(a?.pendingOutcome?b.potentialReturn:null):a.comparisonReturnedCents/100;
  return `<article class="bet-record" data-bet-id="${esc(b.id)}"><div class="bet-record-heading"><span class="bet-status ${esc(r.status)}">${esc(label(r.status))}</span><time datetime="${esc(b.placedOn||b.createdAt)}" ${b.placedOn?`title="Added to journal ${esc(date(b.createdAt))}; original placement time not recorded"`:""}>${esc(loggedDate(b))}</time><button class="text-button" data-archive="${esc(b.id)}">${b.archived?'Restore':'Archive'}</button></div>${new Set(b.legs.map(l=>l.gameId)).size===1?`<a class="text-button" href="/courtside-replay.html?ticket=${encodeURIComponent(b.id)}">Game replay →</a>`:''}<h3>${[...new Set(b.legs.map(l=>l.gameLabel))].map(label=>matchupLabel(label,{size:24})).join(' · ')}<small>${esc(bookLabel(b))} · ${b.legs.length} ${b.legs.length===1?'leg':'legs'}</small></h3><div class="bet-record-money"><div><span>${b.funding==='bonus'?'Free-bet amount':'Stake'}</span><strong>${esc(money(b.stake))}</strong></div><div><span>Logged odds${b.boostPercent?' · boosted':''}</span><strong>${esc(formatAmerican(americanOdds(b.decimal)))}</strong></div><div><span>${confirmed?'Cash returned · confirmed':r.returned==null?'Potential return':'Calculated return'}</span><strong>${returned==null?'Unknown':esc(money(returned))}</strong></div><div><span>${confirmed?'Net P/L · confirmed':'Net P/L · calculated'}</span><strong class="${net>0?'positive':net<0?'negative':''}">${net==null?'—':esc(money(net/100))}</strong></div></div><p class="bet-record-basis">${confirmed?'User-confirmed sportsbook settlement':r.manual?'Manual entry · reconciliation needed':b.priceSource==='quote'?'Entered '+bookLabel(b)+' ticket price':b.priceSource==='estimate'?'Estimated price · independent-legs calculation':'Calculated from individual leg prices'}${b.funding==='bonus'?' · Free-bet cash accounting; promotional stake '+(b.bonusStakeReturned?'included on wins':'excluded from winnings'):''}${b.boostPercent?' · '+esc(b.boostPercent)+'% profit boost':''}${estimated?' · returns use the logged estimate':''}</p>${b.notes?`<p>${esc(b.notes)}</p>`:''}<details class="bet-leg-details" data-leg-details="${esc(b.id)}" ${open?'open':''}><summary>Selections and results</summary><ul>${b.legs.map(leg=>{
   const result=results.get(leg.id)||{status:'pending'},unit=leg.metric==='FG3M'?'3PM':leg.metric;
   return `<li><div><strong><a class="player-research-link" href="${esc(explorerURL(leg))}">${playerIdentity(leg,{size:28})}</a> <span>${milestoneLabel(leg.threshold,leg.metric)}</span></strong><small>${esc(leg.gameLabel)} · ${esc(legPrice(leg))} · <a href="https://www.nba.com/game/${esc(leg.gameId)}/box-score" target="_blank" rel="noreferrer">NBA box score ↗</a></small><small>${esc(result.reason||'Waiting for final NBA box score.')}</small></div><div class="bet-leg-result"><span class="bet-status ${esc(result.status)}">${esc(label(result.status))}</span>${result.actual!=null?`<strong>${esc(result.actual)} ${esc(unit)}</strong>`:''}</div></li>`;
  }).join('')}</ul></details><div class="bet-record-footer"><small>${r.lastCheckedAt?'NBA checked '+esc(date(r.lastCheckedAt)):b.entrySource==='historical-import'?'Imported '+esc(date(b.createdAt)):'Waiting for game time'}${r.manual?' · auto grading paused':''}</small><details class="bet-adjustment"><summary>Record payout / correction</summary><form data-settle="${esc(b.id)}"><label>Result<select name="status"><option value="won" ${r.status==='won'?'selected':''}>Won</option><option value="lost" ${r.status==='lost'?'selected':''}>Lost</option><option value="void" ${r.status==='void'?'selected':''}>Void · full refund</option><option value="refunded" ${r.status==='refunded'?'selected':''}>Refund · partial / full</option><option value="cashout" ${r.status==='cashout'?'selected':''}>Cashed out</option></select></label><label>Actual cash credited · CAD<input name="returned" type="number" min="0" max="1000000000" step="0.01" placeholder="Enter sportsbook cash return" value="${confirmed?esc(r.returned):''}"></label><label>Bookmaker reference / correction note<input name="note" maxlength="300" value="${esc(r.manualNote||'')}"></label><button class="button-outline" type="submit">Save settlement</button></form>${r.manual?`<button class="text-button" data-auto="${esc(b.id)}">Resume automatic grading</button>`:''}</details></div></article>`;
 }).join('')||`<div class="bet-log-empty"><strong>${loaded?'No bets in this view yet.':'Loading your bet log…'}</strong><p>Choose your legs and stake, then select “Log this bet” in the slip.</p></div>`);
 $('bet-log-list').querySelectorAll('[data-archive]').forEach(button=>button.addEventListener('click',()=>void mutate('/api/bets/'+button.dataset.archive+'/archive',{archived:!bets.find(b=>b.id===button.dataset.archive).archived})));
 $('bet-log-list').querySelectorAll('[data-auto]').forEach(button=>button.addEventListener('click',()=>void mutate('/api/bets/'+button.dataset.auto+'/settlement',{status:'auto'})));
 $('bet-log-list').querySelectorAll('[data-settle]').forEach(form=>{
  const updateReturn=()=>{const status=form.elements.status.value,input=form.elements.returned,ticket=bets.find(b=>b.id===form.dataset.settle);input.readOnly=['lost','void'].includes(status);input.required=true;if(status==='lost')input.value='0';else if(status==='void')input.value=ticket.funding==='bonus'?'0':String(ticket.stake);};
  form.elements.status.addEventListener('change',()=>{form.elements.returned.value='';updateReturn();});updateReturn();
  form.addEventListener('submit',async event=>{event.preventDefault();if(form.dataset.saving)return;const values=new FormData(form),button=form.querySelector('[type=submit]');form.dataset.saving='true';button.disabled=true;button.textContent='Saving…';document.activeElement?.blur();try{await mutate('/api/bets/'+form.dataset.settle+'/settlement',{status:values.get('status'),returned:values.get('returned'),confirmed:true,note:values.get('note')});}finally{delete form.dataset.saving;if(button.isConnected){button.disabled=false;button.textContent='Save settlement';}}});
 });
}
async function load(){
 const version=++loadVersion;
 try{
  const data=await api('/api/bets');
  if(version!==loadVersion)return;
  bets=data.bets;checking=data.check.running;loaded=true;
  config.onBetsChange?.(bets);
  const check=data.check;
  $('bet-log-status').textContent=checking?'Checking final NBA box scores…':check.unavailableGames?`${check.unavailableGames} ${check.unavailableGames===1?'game is':'games are'} unavailable from NBA Stats. Pending bets will be retried automatically.`:check.lastFinishedAt?'Last check '+date(check.lastFinishedAt):'Automatic checks run while the app server is running.';
  render();syncBetLogButton();
  clearTimeout(pollTimer);
  if(checking&&$('bet-log-dialog').open)pollTimer=setTimeout(load,2000);
 }catch(error){$('bet-log-status').textContent=error.message;}
}
async function mutate(path,body){
 try{await api(path,body);await load();}
 catch(error){const wasChecking=checking;checking=false;if(wasChecking)render();config.notify(error.message);$('bet-log-status').textContent=error.message;}
}
async function save(){
 if(saving)return;
 let pending=null;
 try{
  const draft=config.getDraft(),fingerprint=ticketKey(draft),book=draftBook(draft);
  let entry=loggedByBook[book];
  if(entry?.fingerprint!==fingerprint||entry.betId)entry=loggedByBook[book]={fingerprint,requestId:crypto.randomUUID(),draft};
  pending={fingerprint,book,requestId:entry.requestId};
  remember();saving=true;lastSaveError='';syncBetLogButton();
  const data=await api('/api/bets',betLogRequest({...(entry.draft||draft),requestId:entry.requestId,...entry.override}));
  entry.betId=data.bet.id;remember();
  bets=[data.bet,...bets.filter(bet=>bet.id!==data.bet.id)];
  render();config.onBetsChange?.(bets);
  // An edit or sportsbook switch while saving belongs to the next ticket.
  let currentFingerprint='';
  try{currentFingerprint=ticketKey(config.getDraft());}catch{}
  if(currentFingerprint===fingerprint)config.onLogged?.();
  config.notify('Bet logged. Final NBA results will be checked automatically.');
  $('bet-log-filter').value='all';
  $('bet-log-dialog').showModal();
  await load();
 }catch(error){
  if(error.data?.code==='DUPLICATE_BET'&&pending){
   let current='';try{current=ticketKey(config.getDraft());}catch{}
   if(current===pending.fingerprint){
    duplicatePending={...pending,matches:error.data.duplicates};
    $('duplicate-bet-summary').textContent=`${error.data.duplicates.length} matching ${error.data.duplicates.length===1?'ticket is':'tickets are'} already logged. Your current slip has not been added again.`;
    $('duplicate-bet-list').innerHTML=error.data.duplicates.map(b=>`<div class="duplicate-bet-record"><strong>${esc(bookLabel(b))} · ${esc(money(b.stake))}${b.funding==='bonus'?' free bet':''}</strong><small>${esc(loggedDate(b))} · ${esc(formatAmerican(americanOdds(b.decimal)))} · ${b.legs.length} legs</small></div>`).join('');
    $('duplicate-bet-dialog').showModal();
   }else config.notify('A matching ticket is already logged. Your newer draft was kept.');
  }else{lastSaveError=error.message;config.notify(error.message);}
 }
 finally{saving=false;syncBetLogButton();}
}
export function setupBetLog(settings){
 config=settings;
 setupReconciliation({getBets:()=>bets,onSaved:()=>load()});
 $('bet-log-save').addEventListener('click',save);
 $('duplicate-bet-cancel').addEventListener('click',()=>$('duplicate-bet-dialog').close());
 $('duplicate-bet-dialog').addEventListener('close',()=>{duplicatePending=null;});
 $('duplicate-bet-another').addEventListener('click',()=>{
  const pending=duplicatePending;if(!pending)return;
  let current='';try{current=ticketKey(config.getDraft());}catch{}
  const entry=loggedByBook[pending.book];
  if(current!==pending.fingerprint||entry?.requestId!==pending.requestId){$('duplicate-bet-dialog').close();config.notify('Your slip changed. Review the current ticket before logging.');return;}
  entry.override={allowDuplicate:true,duplicateOf:pending.matches[0].id};remember();$('duplicate-bet-dialog').close();void save();
 });
 $('duplicate-bet-view').addEventListener('click',async()=>{
  const id=duplicatePending?.matches[0]?.id;$('duplicate-bet-dialog').close();$('bet-log-filter').value='all';$('bet-log-dialog').showModal();await load();
  $('bet-log-list').querySelector(`[data-bet-id="${CSS.escape(id||'')}"]`)?.scrollIntoView({block:'center'});
 });
 $('bet-log-open').addEventListener('click',()=>{$('bet-log-dialog').showModal();void load();});
 $('bet-log-filter').addEventListener('change',render);
 $('bet-log-check').addEventListener('click',async()=>{checking=true;render();await mutate('/api/bets/check',{});});
 $('bet-log-dialog').addEventListener('close',()=>clearTimeout(pollTimer));
 document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')void load();});
 setInterval(()=>{if(document.visibilityState==='visible')void load();},30000);
 syncBetLogButton();void load();
}
