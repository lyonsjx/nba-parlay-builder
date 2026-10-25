// Read-only analysis of the wager journal. No model inference or betting actions.
export const VERSION='sgp-portfolio-risk-v1';
export const COMPONENTS={PTS:['PTS'],REB:['REB'],AST:['AST'],FG3M:['FG3M'],PRA:['PTS','REB','AST'],PR:['PTS','REB'],PA:['PTS','AST'],RA:['REB','AST'],STL:['STL'],BLK:['BLK'],TOV:['TOV']};
const teams=new Set('ATL BOS BKN CHA CHI CLE DAL DEN DET GSW HOU IND LAC LAL MEM MIA MIL MIN NOP NYK OKC ORL PHI PHX POR SAC SAS TOR UTA WAS'.split(' '));
const aliases={WSH:'WAS',BRK:'BKN',CHO:'CHA',PHO:'PHX',NO:'NOP',NY:'NYK',GS:'GSW',SA:'SAS'};
const hasMetric=k=>typeof k==='string'&&Object.hasOwn(COMPONENTS,k);
const finite=v=>typeof v==='number'&&Number.isFinite(v);
export function cents(v){if(!finite(v)||v<0)return null;const n=Math.round(v*100);return Number.isSafeInteger(n)&&Math.abs(v*100-n)<.00001?n:null;}
export function validDay(v){return typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v+'T12:00:00Z'))&&new Date(v+'T12:00:00Z').toISOString().slice(0,10)===v;}
export function instant(v){return typeof v==='string'&&validDay(v.slice(0,10))&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(v)&&Number.isFinite(Date.parse(v));}
export function slateDay(v){if(!instant(v))return null;const p=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'America/Toronto',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date(v)).map(x=>[x.type,x.value]));return `${p.year}-${p.month}-${p.day}`;}
export function weekStart(day){if(!validDay(day))return null;const d=new Date(day+'T12:00:00Z');d.setUTCDate(d.getUTCDate()-(d.getUTCDay()+6)%7);return d.toISOString().slice(0,10);}
export function parseLimit(v){if(v===null||v===undefined||v==='')return null;if(!/^\d+(?:\.\d{1,2})?$/.test(String(v)))throw Error('Use a non-negative amount with at most two decimal places, or leave blank.');const n=Number(v);if(n>100000000||cents(n)===null)throw Error('Limit must be between $0 and $100,000,000.');return n;}
export function contractKey(l){return JSON.stringify([l.gameId,l.playerId,l.metric,l.threshold]);}
export function playerEventKey(l){return JSON.stringify([l.gameId,l.playerId]);}
export const metricLabel=m=>m==='FG3M'?'3PM':m;
export const legLabel=l=>`${l.name} ${l.threshold}+ ${metricLabel(l.metric)}`;
function stable(v){if(Array.isArray(v))return '['+v.map(stable).join(',')+']';if(v&&typeof v==='object')return '{'+Object.keys(v).sort().map(k=>JSON.stringify(k)+':'+stable(v[k])).join(',')+'}';return JSON.stringify(v);}
function matchup(label){const m=typeof label==='string'&&label.trim().match(/^([A-Z]{2,3})\s*@\s*([A-Z]{2,3})$/);if(!m)return null;const pair=m.slice(1).map(x=>aliases[x]||x);return pair[0]!==pair[1]&&pair.every(x=>teams.has(x))?pair:null;}
function verifiedSettlement(t,cash,now){
 const s=t.settlement||{},returned=cents(s.returned);
 if(t.accounting){
  const a=t.accounting;
  if(a.version!=='bet-accounting-v1'||a.scope!=='wager'||!a.valid||!a.confirmed||!Number.isSafeInteger(a.actualReturnedCents)||a.actualReturnedCents<0||a.cashStakeCents!==cash||!instant(a.confirmedAt)||Date.parse(a.confirmedAt)>Date.parse(now))return null;
  return {status:a.outcome,returned:a.actualReturnedCents,profit:a.actualReturnedCents-cash,at:a.confirmedAt,source:'User-reported sportsbook cash settlement'};
 }
 if(s.manual!==true||s.cashConfirmed===false||!['won','lost','void','refunded','cashout'].includes(s.status)||returned===null||!instant(s.settledAt)||Date.parse(s.settledAt)>Date.parse(now))return null;
 if(s.status==='lost'&&returned!==0||s.status==='void'&&returned!==cash||s.status==='refunded'&&returned>cash||s.status==='won'&&returned<=0)return null;
 return {status:s.status,returned,profit:returned-cash,at:s.settledAt,source:'User-confirmed bookmaker settlement'};
}
export function normalizeWagers(records,{source,includeArchived=false,now=new Date().toISOString()}={}){
 if(source!=='wager-log'||!Array.isArray(records)||!instant(now))throw Error('An actual wager-log response and valid assessment time are required.');
 const quality={researchExcluded:0,archivedExcluded:0,archivedIncluded:0,duplicateCopies:0,conflictingIds:0,invalidTickets:0,invalidLegs:0,unknownDates:0,multiDateTickets:0,unknownPayouts:0,unverifiedSettlements:0,otherCurrencies:0,missingPlayerIds:0};
 const seen=new Map(),conflict=new Set();
 for(const r of records){if(!r||typeof r!=='object'){quality.invalidTickets++;continue;}if(r.researchOnly===true||(r.kind!==undefined&&r.kind!=='wager')||r.predictedAt){quality.researchExcluded++;continue;}if(r.archived===true){if(!includeArchived){quality.archivedExcluded++;continue;}quality.archivedIncluded++;}if(typeof r.id!=='string'||!r.id){quality.invalidTickets++;continue;}if(seen.has(r.id)){if(stable(seen.get(r.id))!==stable(r))conflict.add(r.id);else quality.duplicateCopies++;}else seen.set(r.id,r);}
 quality.conflictingIds=conflict.size;const tickets=[];
 for(const r of seen.values()){
  if(conflict.has(r.id))continue;
  const stake=cents(r.stake);if(stake===null||stake<=0||stake>1000000||!Array.isArray(r.legs)||!r.legs.length||r.legs.length>8||!['cash','bonus',undefined].includes(r.funding)){quality.invalidTickets++;continue;}
  if((r.currency||'CAD')!=='CAD'){quality.otherCurrencies++;continue;}
  const legs=[],identities=new Set();let complete=true;
  for(const raw of r.legs){
   if(!raw||!/^\d{10}$/.test(raw.gameId)||!hasMetric(raw.metric)||!Number.isSafeInteger(raw.threshold)||raw.threshold<=0||raw.threshold>1000){quality.invalidLegs++;complete=false;continue;}
   const playerId=String(raw.playerId||'');if(!/^\d+$/.test(playerId)){quality.missingPlayerIds++;complete=false;}
   const l={gameId:raw.gameId,playerId:/^\d+$/.test(playerId)?playerId:null,name:String(raw.name||'Unidentified player').slice(0,100),metric:raw.metric,threshold:raw.threshold,gameLabel:String(raw.gameLabel||raw.gameId).slice(0,100),startsAt:raw.startsAt};
   // Missing IDs never merge names into a supposedly verified player identity.
   const key=l.playerId?contractKey(l):null;if(key&&identities.has(key)){quality.invalidLegs++;complete=false;continue;}if(key)identities.add(key);legs.push(l);
  }
  const dates=r.legs.map(l=>slateDay(l?.startsAt)),unique=[...new Set(dates)].sort();
  const day=dates.every(Boolean)?unique[0]:'unknown';if(day==='unknown')quality.unknownDates++;if(unique.filter(Boolean).length>1)quality.multiDateTickets++;
  const cash=r.funding==='bonus'?0:stake,rawPayout=cents(r.potentialReturn),payout=rawPayout!==null&&rawPayout<=100000000000?rawPayout:null,settlement=verifiedSettlement(r,cash,now);
  if(payout===null)quality.unknownPayouts++;if(!settlement)quality.unverifiedSettlements++;
  const quote=r.priceSource==='quote'&&finite(r.quotedAmerican)&&Math.abs(r.quotedAmerican)>=100;
  tickets.push({id:r.id,book:r.book==='fanduel'?'FanDuel':r.book==='bet365'?'bet365':String(r.book||'Unknown book'),stake,cash,bonus:r.funding==='bonus'?stake:0,payout,priceBasis:quote?'quote':'hypothetical',boost:finite(r.boostPercent)&&r.boostPercent>=0?r.boostPercent:null,day,legs,complete,settlement,nbaStatus:r.settlement?.status||'pending'});
 }
 return {tickets,quality};
}
// Bounds implied by one exact final total. All stats are nonnegative counts.
// FG3M also entails at least 3 points per made three; the converse is only a bound.
export function outcomeBounds(observed,total,target){
 if(!hasMetric(observed)||!hasMetric(target)||!Number.isSafeInteger(total)||total<0)throw Error('Use a supported statistic and a non-negative whole-number final total.');
 if(observed===target)return {min:total,max:total};
 const a=COMPONENTS[observed],b=COMPONENTS[target];let min=0,max=null;
 if(a.every(x=>b.includes(x)))min=total;
 if(b.every(x=>a.includes(x)))max=total;
 if(observed==='FG3M'&&b.includes('PTS'))min=Math.max(min,3*total);
 if(target==='FG3M'&&a.includes('PTS'))max=Math.floor(total/3);
 return {min,max};
}
export function implies(a,b){return a.gameId===b.gameId&&a.playerId&&a.playerId===b.playerId&&outcomeBounds(a.metric,a.threshold,b.metric).min>=b.threshold;}
const total=(rows,key)=>rows.reduce((n,r)=>n+(r[key]??0),0);
function summarize(rows){const verified=rows.filter(t=>t.settlement);return {tickets:rows.length,stake:total(rows,'stake'),cash:total(rows,'cash'),bonus:total(rows,'bonus'),maxCashLoss:total(rows,'cash'),unconfirmedCash:total(rows.filter(t=>!t.settlement),'cash'),knownPayout:total(rows,'payout'),payoutUnknown:rows.filter(t=>t.payout===null).length,quotePayout:total(rows.filter(t=>t.priceBasis==='quote'),'payout'),hypotheticalPayout:total(rows.filter(t=>t.priceBasis==='hypothetical'),'payout'),confirmedTickets:verified.length,confirmedStaked:total(verified,'cash'),confirmedReturned:verified.reduce((n,t)=>n+t.settlement.returned,0),confirmedProfit:verified.reduce((n,t)=>n+t.settlement.profit,0),unconfirmedTickets:rows.length-verified.length};}
function group(rows,key,label){const map=new Map();for(const t of rows)for(const l of t.legs){const k=key(l);if(k===null||k===undefined)continue;if(!map.has(k))map.set(k,{key:k,label:label(l),ticketIds:new Set(),legReferences:0,legs:[]});const r=map.get(k);r.ticketIds.add(t.id);r.legReferences++;r.legs.push(l);}return [...map.values()].map(r=>({...r,tickets:r.ticketIds.size,ticketIds:[...r.ticketIds],cashAtStake:rows.filter(t=>r.ticketIds.has(t.id)).reduce((s,t)=>s+t.cash,0)})).sort((a,b)=>b.tickets-a.tickets||b.cashAtStake-a.cashAtStake||a.key.localeCompare(b.key));}
export function analyzePortfolio(records,{source,slate,limits={},includeArchived=false,now=new Date().toISOString()}={}){
 const {tickets,quality}=normalizeWagers(records,{source,includeArchived,now});if(slate!=='unknown'&&!validDay(slate))throw Error('Select an NBA slate date.');
 const rows=tickets.filter(t=>t.day===slate),summary=summarize(rows),week=weekStart(slate),weekly=tickets.filter(t=>week&&weekStart(t.day)===week),weeklyCash=total(weekly,'cash');
 const daily=parseLimit(limits.daily),weeklyLimit=parseLimit(limits.weekly);
 const check=(limit,value,available=true)=>({limit:limit===null?null:cents(limit),recordedCash:available?value:null,available,exceeded:available&&limit!==null&&value>cents(limit)});
 const players=group(rows,l=>l.playerId,l=>l.name),contracts=group(rows,l=>l.playerId?contractKey(l):null,legLabel),games=group(rows,l=>l.gameId,l=>l.gameLabel),categories=group(rows,l=>l.metric,l=>metricLabel(l.metric));
 const teamMap=new Map(),unknownTeamGames=[];
 for(const g of games){const pairs=[...new Set(g.legs.map(l=>matchup(l.gameLabel)).map(x=>x?JSON.stringify(x):'unknown'))];if(pairs.length!==1||pairs[0]==='unknown'){unknownTeamGames.push(g.key);continue;}for(const code of JSON.parse(pairs[0])){if(!teamMap.has(code))teamMap.set(code,new Set());for(const id of g.ticketIds)teamMap.get(code).add(id);}}
 const sharedTeams=[...teamMap].map(([code,ids])=>({key:code,label:code,ticketIds:[...ids],tickets:ids.size,cashAtStake:total(rows.filter(t=>ids.has(t.id)),'cash')})).sort((a,b)=>b.tickets-a.tickets||a.key.localeCompare(b.key));
 const events=group(rows,l=>l.playerId?playerEventKey(l):null,l=>`${l.name} · ${l.gameLabel}`),logical=[],statistical=[];
 for(const event of events){const unique=[...new Map(event.legs.map(l=>[contractKey(l),l])).values()];for(let i=0;i<unique.length;i++)for(let j=i+1;j<unique.length;j++){
  const a=unique[i],b=unique[j],forward=implies(a,b),reverse=implies(b,a);const ids=rows.filter(t=>t.legs.some(l=>l.playerId&&[contractKey(a),contractKey(b)].includes(contractKey(l)))).map(t=>t.id);
  if(forward||reverse)logical.push({stronger:forward?a:b,weaker:forward?b:a,ticketIds:ids,type:'logical-implication'});
  else statistical.push({a,b,ticketIds:ids,sharedComponents:COMPONENTS[a.metric].filter(x=>COMPONENTS[b.metric].includes(x)),correlation:null,type:'unquantified-same-player-association'});
 }}
 const ticketLinks=[];for(let i=0;i<rows.length;i++)for(let j=i+1;j<rows.length;j++){const a=rows[i],b=rows[j];if(!a.complete||!b.complete)continue;const ab=b.legs.every(l=>a.legs.some(r=>implies(r,l))),ba=a.legs.every(l=>b.legs.some(r=>implies(r,l)));if(ab||ba)ticketLinks.push({strongerId:ab?a.id:b.id,weakerId:ab?b.id:a.id,type:ab&&ba?'equivalent-outcome-requirements':'sufficient-ticket-implication'});}
 return {version:VERSION,assessedAt:now,includeArchived,slate,weekStart:week,availableSlates:[...new Set(tickets.map(t=>t.day))].sort().reverse(),summary,quality,tickets:rows,exposure:{players,contracts,games,teams:sharedTeams,categories,events,logical,statistical,ticketLinks,unknownTeamGames},limits:{daily:check(daily,summary.cash,slate!=='unknown'),weekly:check(weeklyLimit,weeklyCash,!!week),unassignedCash:total(tickets.filter(t=>t.day==='unknown'),'cash'),basis:'CAD cash outlay on the first game date in America/Toronto; Monday–Sunday week. Free-bet face values are separate.'},dependency:{portfolioWinProbability:null,portfolioLossProbability:null,correlations:null,status:'unsupported',reason:'Frozen shadow models estimate supported complete-ticket conjunctions, not a coherent joint distribution over multiple overlapping tickets. No independence assumption, cross-ticket correlation coefficient or portfolio probability is inferred.'},notes:['Potential payout sums recorded returns if every ticket wins, including each ticket’s logged boost/free-bet terms; it is not a sportsbook guarantee or a feasible-outcome proof.','Maximum cash loss is original cash outlay at placement, not an additional possible loss after settlement.','Confirmed returns are user-confirmed bookmaker settlements only; automatic NBA grades and multiplied prices do not verify actual payments.','Research tickets are excluded. Archived records are excluded unless explicitly included; separate intentionally logged wagers remain separate even if selections match.','Team concentration means teams in recorded matchups, not reconstructed player-team assignments. Exposure amounts overlap and must not be added.']};
}
export function scenario(portfolio,{eventKey,metric,total:observed}){
 if(!portfolio.exposure.events.some(e=>e.key===eventKey))throw Error('Choose a recorded player and game.');outcomeBounds(metric,observed,metric);
 const affected=portfolio.tickets.filter(t=>t.legs.some(l=>l.playerId&&playerEventKey(l)===eventKey)).map(t=>{
  const failed=[],met=[],unknown=[];
  for(const l of t.legs){if(!l.playerId||playerEventKey(l)!==eventKey){unknown.push(l);continue;}const b=outcomeBounds(metric,observed,l.metric);if(b.max!==null&&b.max<l.threshold)failed.push(l);else if(b.min>=l.threshold)met.push(l);else unknown.push(l);}
  return {ticketId:t.id,book:t.book,cash:t.cash,bonus:t.bonus,payout:t.payout,failed,met,unknown,status:failed.length?'ruled-out':t.complete&&!unknown.length?'requirements-met':'undetermined'};
 });
 return {eventKey,metric,total:observed,affected,ruledOutTickets:affected.filter(t=>t.status==='ruled-out').length,cashOnRuledOutTickets:total(affected.filter(t=>t.status==='ruled-out'),'cash'),note:'Descriptive final-stat scenario, not a forecast, settlement or realized loss. Other player totals, bookmaker void rules and payments are unresolved.'};
}
