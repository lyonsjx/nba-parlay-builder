// Descriptive research only. Never imported by the optimizer or payout modules.
import {ticketIdentity,contractKey} from './candidate-pool.mjs';
import {decimalOdds,legDecimal,priceAvailable} from './points-math.mjs';
import {checkExactQuote,financialTerms,priceSignature} from './sgp-pricing.mjs';
import {logicalRedundancies,evaluateCompatibility} from './sgp-compatibility.mjs';
const ms=x=>Date.parse(x),finite=x=>typeof x==='number'&&Number.isFinite(x),TTL=900000;
const observationDay=v=>new Intl.DateTimeFormat('en-CA',{timeZone:'America/Toronto',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(v));
const bookName=b=>b==='fanduel'?'FanDuel':b==='bet365'?'bet365':String(b||'unknown');
const validContracts=ls=>Array.isArray(ls)&&ls.length>=2&&ls.length<=20&&ls.every(l=>['fanduel','bet365'].includes(l.book)&&/^\d{10}$/.test(l.gameId)&&l.playerId!=null&&typeof l.metric==='string'&&finite(l.threshold)&&l.threshold>0)&&new Set(ls.map(contractKey)).size===ls.length&&new Set(ls.map(l=>l.book)).size===1&&new Set(ls.map(l=>l.gameId)).size===1;
const same=(a,b)=>ticketIdentity(a)===ticketIdentity(b);
const stats=vs=>{const a=vs.filter(finite).sort((a,b)=>a-b),q=p=>{if(!a.length)return null;const i=(a.length-1)*p,lo=Math.floor(i),hi=Math.ceil(i);return a[lo]+(a[hi]-a[lo])*(i-lo);};return {n:a.length,min:a[0]??null,median:q(.5),p10:q(.1),p90:q(.9),max:a.at(-1)??null,mean:a.length?a.reduce((x,y)=>x+y,0)/a.length:null};};
const bucket=p=>p==null?'unknown':p<.1?'0–10%':p<.25?'10–25%':p<.5?'25–50%':p<.75?'50–75%':'75–100%';
function probability(legs){const ps=legs.map(l=>l.recommendation?.estimatedHit);return ps.every(p=>finite(p)&&p>=0&&p<=100)?ps.reduce((a,p)=>a*p/100,1):null;}
function refFor(event,forecasts){
 const matching=forecasts.filter(f=>validContracts(f.legs)&&same(f.legs,event.legs)&&finite(ms(f.predictedAt))&&ms(f.predictedAt)<=ms(event.observedAt));
 matching.sort((a,b)=>ms(b.predictedAt)-ms(a.predictedAt));return matching[0]||null;
}
function pairs(legs){const out=new Set();for(let i=0;i<legs.length;i++)for(let j=i+1;j<legs.length;j++)out.add([legs[i].metric,legs[j].metric].sort().join(' + ')+(legs[i].playerId===legs[j].playerId?' · same player':' · different players'));return [...out];}
export function prepareEvents(data){
 const events=[],observations=data.compatibility||[],contexts=new Map((data.contexts||[]).map(c=>[c.observationId,c]));
 const superseded=new Set(observations.map(e=>e.supersedes).filter(Boolean));
 for(const e of observations){
  if(superseded.has(e.id))continue;
  for(const [q,part] of [[e.quote,'full'],[e.baseQuote,'base']]){
   if(!q)continue;events.push({source:'compatibility',sourceId:e.id+':'+part,observationId:e.id,quote:q,legs:q.legs||[],observedAt:q.observedAt,book:e.book,
    status:part==='base'?'accepted':e.status,scope:part==='base'?'ticket':e.scope,allLegsAccepted:q.allLegsAccepted===true,
    terms:q.terms||e.terms,probability:part==='full'?contexts.get(e.id)?.probability??null:null,probabilityBasis:contexts.get(e.id)?.probabilityBasis||'No matching pre-observation forecast',
    timeBasis:'user observation timestamp',pairGroup:e.id,termsConfirmed:part==='base'?q.termsConfirmed===true:e.baseQuote?.termsConfirmed===true,
    declaredTicketId:q.ticketId,declaredQuoteLegs:q.legs,explicitTerms:q.terms||e.terms});
  }
 }
 for(const q of data.shadowQuotes||[])events.push({source:'legacy-shadow-quote',sourceId:q.id,quote:q,legs:q.contracts,observedAt:q.receivedAt,book:q.book,status:'unknown',scope:'ticket',allLegsAccepted:false,
  terms:{stake:q.stake,boost:q.boost,funding:'unknown',bonusStakeReturned:false},probability:null,timeBasis:'server entry timestamp; actual observation time/acceptance unconfirmed'});
 for(const b of data.bets||[]){
  if(b.archived||b.quotedAmerican==null)continue;
  const q=b.quoteObservation,terms=q?.terms||{stake:b.stake,boost:b.boostPercent,funding:b.funding||'cash',bonusStakeReturned:!!b.bonusStakeReturned};
  events.push({source:'wager-journal',sourceId:b.id,quote:{...q,american:b.quotedAmerican},legs:b.legs,observedAt:q?.observedAt||null,recordedAt:b.createdAt,book:b.book,status:q?.allLegsAccepted?'accepted':'unknown',scope:'ticket',
   allLegsAccepted:q?.allLegsAccepted===true,terms,probability:null,timeBasis:q?.observedAt?'preserved user observation timestamp':'missing quote timestamp; wager creation time is not substituted',
   declaredTicketId:q?.ticketId,declaredQuoteLegs:q?.legs,quoteMismatch:q&&Number(q.american)!==Number(b.quotedAmerican),explicitTerms:q?.terms});
 }
 // Bound quote payloads from forecasts are references to actual entry events,
 // never additional observations generated from multiplied individual prices.
 for(const f of data.forecasts||[]){const q=f.payout?.actualQuote;if(!q)continue;events.push({source:'bound-shadow-quote',sourceId:f.sourceId,quote:q,legs:f.legs,book:f.book,observedAt:q.receivedAt,status:'unknown',scope:'ticket',allLegsAccepted:false,
   terms:{stake:q.stake,boost:q.boost,funding:f.settings?.funding||'cash',bonusStakeReturned:!!f.settings?.bonusStakeReturned},probability:null,timeBasis:'bound legacy entry; acceptance unconfirmed'});}
 const normalized=[],seen=new Map();
 for(const e of events){
  const reasons=[];e.legs=e.legs||[];
  if(!validContracts(e.legs)){reasons.push('invalid_or_mixed_game_contracts');e.contractsValid=false;}else{e.contractsValid=true;e.ticketId=ticketIdentity(e.legs);e.gameId=e.legs[0].gameId;if(e.book!==e.legs[0].book)reasons.push('book_mismatch');}
  if(e.quote.book&&e.quote.book!==e.book)reasons.push('quote_book_mismatch');
  if(e.declaredTicketId&&e.contractsValid&&e.declaredTicketId!==e.ticketId)reasons.push('quote_ticket_identity_mismatch');
  if(e.declaredQuoteLegs&&e.contractsValid&&!same(e.legs,e.declaredQuoteLegs))reasons.push('quote_contract_snapshot_mismatch');
  if(e.quoteMismatch)reasons.push('quote_odds_mismatch');
  try{e.actualDecimal=decimalOdds(e.quote.american);}catch{reasons.push('invalid_preboost_quote');}
  if(!finite(ms(e.observedAt)))reasons.push('missing_quote_observation_timestamp');
  if(finite(ms(e.observedAt))&&ms(e.observedAt)>ms(data.capturedAt)+120000)reasons.push('future_quote_timestamp');
  if(!e.allLegsAccepted)reasons.push('all_legs_acceptance_unconfirmed');
  if(e.allLegsAccepted&&!['user-observation','sportsbook-response'].includes(e.quote.sourceType))reasons.push('unverified_quote_provenance');
  if(e.contractsValid&&finite(ms(e.observedAt))){const evidence=(data.compatibility||[]).filter(x=>ms(x.observedAt)<=ms(e.observedAt));const c=evaluateCompatibility(e.legs,{evidence,now:ms(e.observedAt)});if(c.conflictingObservations||c.status==='confirmed-rejected')reasons.push('conflicting_or_rejected_compatibility');}
  if(e.scope!=='ticket')reasons.push('pair_scope_not_full_ticket');
  if(!['accepted','redundant'].includes(e.status))reasons.push('acceptance_not_reported');
  let legs=e.declaredQuoteLegs?.every(l=>{try{return finite(legDecimal(l));}catch{return false;}})?e.declaredQuoteLegs:e.legs;const ref=e.contractsValid&&e.observedAt?refFor(e,data.forecasts||[]):null;
  if(!legs.every(l=>{try{return finite(legDecimal(l));}catch{return false;}})&&ref)legs=ref.legs;
  e.referenceLegs=legs;
  try{e.individualProduct=legs.reduce((p,l)=>p*legDecimal(l),1);if(!finite(e.individualProduct)||e.individualProduct<=1)throw Error();}catch{e.individualProduct=null;reasons.push('missing_individual_price_snapshot');}
  const priceAligned=e.individualProduct&&legs.every(l=>finite(ms(l.checkedAt))&&finite(ms(e.observedAt))&&ms(l.checkedAt)<=ms(e.observedAt)+120000&&ms(e.observedAt)-ms(l.checkedAt)<=TTL&&!l.priceStale&&!l.offerUnavailable);
  if(!priceAligned)reasons.push('individual_prices_not_time_aligned');
  // Do not backfill probabilities from later forecasts or today's model.
  const archived=(data.marginalContexts||[]).find(c=>c.book===e.book&&c.ticketId===e.ticketId&&ms(c.observedAt)===ms(e.observedAt)&&finite(ms(c.predictedThrough))&&ms(c.predictedThrough)<=ms(e.observedAt)&&ms(e.observedAt)-ms(c.predictedThrough)<=TTL);
  if(e.probability==null&&archived){e.probability=archived.probability;e.probabilityBasis=archived.probabilityBasis;}
  if(e.probability==null&&ref){e.probability=probability(ref.legs);e.probabilityBasis='matching archived pre-observation Bayesian marginal product; independence';}
  if(!finite(e.probability)||e.probability<0||e.probability>1)e.probability=null;
  const duplicate=e.contractsValid?JSON.stringify([e.book,e.ticketId,e.observedAt,Number(e.quote.american)]):e.source+e.sourceId;
    e.sources=[{source:e.source,id:e.sourceId}];e.reasons=[...new Set(reasons)];e.qualifies=e.reasons.length===0;
  e.ratio=e.qualifies?e.actualDecimal/e.individualProduct:null;e.profitRatio=e.qualifies?(e.actualDecimal-1)/(e.individualProduct-1):null;
  e.relationship=new Set(e.legs.map(l=>l.playerId)).size<e.legs.length?'same-player multi-stat':'different players';e.categoryPairs=pairs(e.legs);e.probabilityRange=bucket(e.probability);
  try{e.logical=validContracts(e.legs)?logicalRedundancies(e.legs):[];}catch{e.logical=[];e.reasons.push('logical_diagnostic_unavailable');e.qualifies=false;e.ratio=null;e.profitRatio=null;}
  e.validNow=false;try{e.validNow=e.qualifies&&checkExactQuote({...e.quote,book:e.book,ticketId:e.ticketId,legs:e.referenceLegs,allLegsAccepted:true,sourceType:'user-observation',terms:e.terms},e.referenceLegs,e.terms,{now:ms(data.capturedAt)}).valid;}catch{}
  e.phase=finite(ms(e.observedAt))&&e.legs.every(l=>finite(ms(l.startsAt)))?(e.legs.every(l=>ms(e.observedAt)<ms(l.startsAt))?'Before scheduled start':'At/after scheduled start'):'Unknown';
  if(seen.has(duplicate)){
   const prior=seen.get(duplicate),sources=[...prior.sources,...e.sources],conflict=prior.referenceConflict||(prior.qualifies&&e.qualifies&&priceSignature(prior.referenceLegs)!==priceSignature(e.referenceLegs));
   if(e.reasons.length<prior.reasons.length)Object.assign(prior,e);
   prior.sources=sources;
   if(conflict){prior.referenceConflict=true;prior.reasons=[...new Set([...prior.reasons,'reference_price_context_conflict'])];prior.qualifies=false;prior.ratio=null;prior.profitRatio=null;prior.validNow=false;}
   continue;
  }
  normalized.push(e);seen.set(duplicate,e);
 }
 const byTime=new Map();for(const e of normalized){if(!e.ticketId||!e.observedAt)continue;const key=JSON.stringify([e.book,e.ticketId,e.observedAt]);if(!byTime.has(key))byTime.set(key,[]);byTime.get(key).push(e);}
 for(const group of byTime.values())if(new Set(group.filter(e=>finite(e.actualDecimal)).map(e=>e.actualDecimal)).size>1)for(const e of group){e.reasons=[...new Set([...e.reasons,'conflicting_exact_quote_values_at_same_time'])];e.qualifies=false;e.ratio=null;e.profitRatio=null;e.validNow=false;}
 return {events:normalized,rawEvents:events.length,superseded:superseded.size};
}
export function incrementalPairs(events){
 const valid=events.filter(e=>e.qualifies),out=[],seen=new Set(),index=new Map();let examined=0;
 for(const e of valid){const key=e.book+'|'+e.gameId+'|'+e.ticketId;if(!index.has(key))index.set(key,[]);index.get(key).push(e);}
 for(const b of valid)for(let removed=0;removed<b.legs.length;removed++){
 const base=b.legs.filter((_,i)=>i!==removed);if(base.length<2)continue;
 for(const a of index.get(b.book+'|'+b.gameId+'|'+ticketIdentity(base))||[]){
  examined++;if(examined>20000||out.length>=2000){out.coverage={truncated:true,candidatesExamined:examined,maximumCandidates:20000,maximumPairs:2000};return out;}
  if(a.book!==b.book||a.gameId!==b.gameId||b.legs.length!==a.legs.length+1||Math.abs(ms(a.observedAt)-ms(b.observedAt))>120000)continue;
  if(!a.legs.every(l=>b.legs.some(x=>contractKey(x)===contractKey(l))))continue;
  const common=b.referenceLegs.filter(l=>a.legs.some(x=>contractKey(x)===contractKey(l)));
  if(priceSignature(a.referenceLegs)!==priceSignature(common))continue;
  const key=a.ticketId+b.ticketId+a.observedAt+b.observedAt;if(seen.has(key))continue;seen.add(key);
  const increase=b.actualDecimal-a.actualDecimal,relative=increase/(a.actualDecimal-1),added=b.legs.find(l=>!a.legs.some(x=>contractKey(x)===contractKey(l)));
  const termsMatch=JSON.stringify(financialTerms(a.terms))===JSON.stringify(financialTerms(b.terms)),confirmed=termsMatch&&a.termsConfirmed&&b.termsConfirmed&&a.pairGroup===b.pairGroup;
  out.push({book:a.book,gameId:a.gameId,baseTicketId:a.ticketId,fullTicketId:b.ticketId,baseObservedAt:a.observedAt,fullObservedAt:b.observedAt,
   baseDecimal:a.actualDecimal,fullDecimal:b.actualDecimal,addedContract:added,preBoostGrossReturnIncreasePerUnitStake:increase,relativePreBoostProfitIncrease:relative,
   zeroPriceContribution:Math.abs(increase)<1e-8,nearZeroPriceContribution:increase>=0&&relative<=.02,
   lowerFullTicketQuote:increase<0,logicalRedundancy:b.logical.some(f=>f.redundant===contractKey(added)),fullTicketHasLogicalRedundancy:!!b.logical.length,termsConfirmed:confirmed,
   boostedCashPayoutChange:confirmed?((b.actualDecimal-a.actualDecimal)*(1+Number(a.terms.boost||0)/100)*Number(a.terms.stake)):null,
   note:'One matched observed comparison, not a general book rule. Near-zero screen is ≤2% extra pre-boost profit; common single prices must be unchanged within two minutes.'});
 }}
 out.coverage={truncated:false,candidatesExamined:examined,maximumCandidates:20000,maximumPairs:2000};return out;
}
export function analyzePricing(data){
 const {events,rawEvents,superseded}=prepareEvents(data),valid=events.filter(e=>e.qualifies);const groupMap=new Map();
 function add(dimension,label,e){const key=dimension+'|'+label;if(!groupMap.has(key))groupMap.set(key,{dimension,label,events:[]});groupMap.get(key).events.push(e);}
 for(const e of events){
  add('Sportsbook',bookName(e.book),e);add('Leg count',String(e.legs.length),e);add('Same-player structure',e.relationship,e);add('Ticket probability (independence)',e.probabilityRange,e);add('Compatibility',e.status,e);add('Scheduled game phase',e.phase,e);
  for(const p of e.categoryPairs)add('Stat category pair',p,e);
 }
 const groups=[...groupMap.values()].map(g=>{const vs=g.events.filter(e=>e.qualifies),games=new Set(vs.map(e=>e.gameId)),dates=new Set(vs.map(e=>observationDay(e.observedAt)));return {dimension:g.dimension,label:g.label,quoteEntries:g.events.length,qualifiedQuotes:vs.length,uniqueGames:games.size,uniqueDates:dates.size,
   decimalRatio:stats(vs.map(e=>e.ratio)),profitRatio:stats(vs.map(e=>e.profitRatio)),recurrenceSupported:vs.length>=10&&games.size>=5&&dates.size>=3,
   inferredRule:false,note:'Descriptive, overlapping groups. Even repeated observations do not establish a universal pricing/compatibility rule.'};});
 const invalid={};for(const e of events)for(const reason of e.reasons)invalid[reason]=(invalid[reason]||0)+1;
 const games=new Set(valid.map(e=>e.gameId)).size,dates=new Set(valid.map(e=>observationDay(e.observedAt))).size,tickets=new Set(valid.map(e=>e.ticketId)).size;
 const criteria={qualifiedQuotes:{actual:valid.length,minimum:300},uniqueGames:{actual:games,minimum:50},uniqueDates:{actual:dates,minimum:30},uniqueTickets:{actual:tickets,minimum:100},
  fanduelQuotes:{actual:valid.filter(e=>e.book==='fanduel').length,minimum:100},bet365Quotes:{actual:valid.filter(e=>e.book==='bet365').length,minimum:100}};
 const incremental=incrementalPairs(events);
 const gaps=Object.entries(criteria).filter(([,v])=>v.actual<v.minimum).map(([k,v])=>`${k}: ${v.actual}/${v.minimum}`);if(data.limits?.truncated)gaps.push('Input cap reached: complete coverage unknown');
 return {version:'sgp-pricing-intelligence-v1',capturedAt:data.capturedAt,dateGrouping:'America/Toronto observation dates',sourceCoverage:{compatibilityObservations:(data.compatibility||[]).length,legacyQuoteEntries:(data.shadowQuotes||[]).length,
   activeWagers:(data.bets||[]).filter(b=>!b.archived).length,activeWagersWithQuotedOdds:(data.bets||[]).filter(b=>!b.archived&&b.quotedAmerican!=null).length,
   wagersWithQuoteProvenance:(data.bets||[]).filter(b=>!b.archived&&b.quoteObservation).length,archivedForecasts:(data.forecasts||[]).length,matchedMarginalContexts:(data.marginalContexts||[]).length,probabilityContextSearchTruncated:!!data.limits?.probabilityContextsTruncated},
  coverage:{rawQuoteReferences:rawEvents,distinctQuoteEvents:events.length,deduplicatedReferences:rawEvents-events.length,supersededObservations:superseded,
   qualifiedPricingComparisons:valid.length,uniqueGames:games,uniqueDates:dates,uniqueTickets:tickets,currentlyFresh:valid.filter(e=>e.validNow).length,invalidReasons:invalid,truncated:!!data.limits?.truncated},
  ratios:{decimal:stats(valid.map(e=>e.ratio)),profit:stats(valid.map(e=>e.profitRatio)),definition:'Actual pre-boost decimal / multiplied individual decimals. Profit ratio compares decimal minus one. Neither ratio is a fair-price estimate or generalized book adjustment.'},
  groups,incremental,incrementalCoverage:incremental.coverage,logicalRedundancies:events.filter(e=>e.logical.length).map(e=>({book:e.book,ticketId:e.ticketId,flags:e.logical})),
  compatibilityObservations:(data.compatibility||[]).map(e=>({id:e.id,book:e.book,gameId:e.gameId,status:e.status,scope:e.scope,observedAt:e.observedAt,superseded:(data.compatibility||[]).some(x=>x.supersedes===e.id),correctionOf:e.supersedes||null,inferredRule:false})),
  model:{status:gaps.length?'deferred-insufficient-data':'coverage-ready-for-separate-study',trained:false,productionActive:false,criteria,gaps,
   note:'Fixed conservative screening floors, not a power guarantee. A future separately reviewed study needs grouped chronological validation and book-specific support; this system never fits or promotes automatically.'},
  events:events.map(e=>({source:e.source,sourceId:e.sourceId,sources:e.sources,book:e.book,gameId:e.gameId,ticketId:e.ticketId,observedAt:e.observedAt,recordedAt:e.recordedAt,timeBasis:e.timeBasis,
   status:e.status,scope:e.scope,phase:e.phase,legs:e.legs,actualAmerican:finite(Number(e.quote.american))?Number(e.quote.american):null,actualDecimal:e.actualDecimal,individualProduct:e.individualProduct,ratio:e.ratio,profitRatio:e.profitRatio,probability:e.probability,probabilityBasis:e.probabilityBasis,
   probabilityRange:e.probabilityRange,qualified:e.qualifies,reasons:e.reasons,terms:e.terms,currentlyFresh:e.validNow,logicalRedundancyCount:e.logical.length})),
  safeguards:{optimizerPayoutMathChanged:false,estimatedQuotesAreExecutable:false,wagersPlaced:false,modelTrained:false,settlementsModified:false,shadowRecordsModified:false},
  limitations:['Manual observations are not independently provider-verified.','No real-time sportsbook API price is inferred from market products.','Unknown timestamps, acceptance, probabilities and unmatched prices stay unknown.','Quote samples are selected by user behaviour; no universal sportsbook rule or profitability claim.']};
}
