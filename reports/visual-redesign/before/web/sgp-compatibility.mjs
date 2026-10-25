// Mathematical implications and scoped observations; no blanket sportsbook bans.
import {contractKey,ticketIdentity} from './candidate-pool.mjs';
import {legDecimal} from './points-math.mjs';
import {cashWinnings} from './ticket-funding.mjs';
import {checkExactQuote,priceSignature,latestExactQuote,QUOTE_TTL_MS} from './sgp-pricing.mjs';
export const COMPATIBILITY_POLICY='scoped-observations-logical-implications-v1';
const masks={PTS:1,REB:2,AST:4,PR:3,PA:5,RA:6,PRA:7,FG3M:8,STL:16,BLK:32,TOV:64};
const samePlayer=(a,b)=>a.playerId!=null&&b.playerId!=null&&a.book===b.book&&a.gameId===b.gameId&&String(a.playerId)===String(b.playerId);
const label=l=>`${l.name||l.playerId} ${l.threshold}+ ${l.metric==='FG3M'?'3PM':l.metric}`;
export function logicalRedundancies(legs){
 const flags=[];
 for(const target of legs){
  const mask=masks[target.metric];if(!mask)continue;
  const sources=legs.filter(l=>l!==target&&samePlayer(l,target)).flatMap(l=>{
   const m=l.metric==='FG3M'&&target.metric!=='FG3M'?1:masks[l.metric],bound=l.metric==='FG3M'&&target.metric!=='FG3M'?3*l.threshold:l.threshold;
   return m&&(m&mask)===m?[{leg:l,mask:m,bound}]:[];
  });
  let best={bound:0,legs:[]};
  function visit(i,used,bound,chosen){if(bound>best.bound)best={bound,legs:chosen};for(let j=i;j<sources.length;j++){const s=sources[j];if(!(used&s.mask))visit(j+1,used|s.mask,bound+s.bound,[...chosen,s.leg]);}}
  visit(0,0,0,[]);
  if(best.bound>=target.threshold)flags.push({type:'logical-implication',affected:[...best.legs,target].map(contractKey),redundant:contractKey(target),logicallyCertain:true,sportsbookConfirmed:false,evidenceStatus:'mathematical',explanation:`${best.legs.map(label).join(' + ')} guarantees ${label(target)}. This target adds no distinct success condition.`});
 }
 return flags;
}
function observationCurrent(e,legs,book,now){
 try{return e.book===book&&['user-observation','sportsbook-response','documented-rule'].includes(e.sourceType)&&['accepted','rejected','redundant'].includes(e.status)&&now-Date.parse(e.observedAt)>=-120000&&now-Date.parse(e.observedAt)<=QUOTE_TTL_MS&&e.legs?.length>=2&&e.legs.every(l=>legs.some(r=>contractKey(r)===contractKey(l)))&&priceSignature(e.legs)===priceSignature(legs.filter(l=>e.legs.some(r=>contractKey(l)===contractKey(r))));}catch{return false;}
}
export function evaluateCompatibility(legs,{book=legs[0]?.book,evidence=[],now=Date.now()}={}){
 const logical=logicalRedundancies(legs),flags=[...logical],id=ticketIdentity(legs),keys=new Set(legs.map(contractKey));
 const superseded=new Set(evidence.map(e=>e.supersedes).filter(Boolean));
 const related=evidence.filter(e=>e.book===book&&e.legs?.every(l=>keys.has(contractKey(l)))&&!superseded.has(e.id));
 const current=related.filter(e=>observationCurrent(e,legs,book,now));
 const exact=current.filter(e=>e.scope==='ticket'&&e.ticketId===id),pairs=current.filter(e=>e.scope==='pair'&&e.pairExplicit===true&&e.legs.length===2);
 const groups=new Map();for(const e of [...exact,...pairs]){const k=e.scope+e.ticketId;if(!groups.has(k))groups.set(k,[]);groups.get(k).push(e);}
 let conflict=false,rejected=false,redundant=false;
 for(const group of groups.values()){
  const statuses=new Set(group.map(e=>e.status));const clashes=statuses.has('accepted')&&(statuses.has('rejected')||statuses.has('redundant'));
  if(clashes){conflict=true;continue;}
  rejected ||= statuses.has('rejected');redundant ||= statuses.has('redundant');
  for(const e of group.filter(e=>e.status!=='accepted'))flags.push({type:'sportsbook-observation',affected:e.legs.map(contractKey),logicallyCertain:false,sportsbookConfirmed:e.sourceType==='sportsbook-response',evidenceStatus:e.sourceType,scope:e.scope,observationId:e.id,observedAt:e.observedAt,explanation:`${e.status==='redundant'?'No increased payout was reported':'Rejection was reported'} for this ${e.scope==='pair'?'explicit pair restriction':'exact ticket'} (${e.sourceType}).`});
 }
 // A fresh exact acceptance contradicting a reported pair restriction remains
 // unresolved, rather than silently generalizing either observation.
 if(exact.some(e=>e.status==='accepted')&&pairs.some(e=>e.status!=='accepted')){conflict=true;rejected=redundant=false;}
 for(let i=0;i<legs.length;i++)for(let j=i+1;j<legs.length;j++)if(samePlayer(legs[i],legs[j])&&legs[i].metric!==legs[j].metric&&!logical.some(f=>f.affected.includes(contractKey(legs[i]))&&f.affected.includes(contractKey(legs[j]))))flags.push({type:'potential-correlation',affected:[contractKey(legs[i]),contractKey(legs[j])],logicallyCertain:false,sportsbookConfirmed:false,evidenceStatus:'statistical-heuristic',explanation:`Same-player ${legs[i].metric} and ${legs[j].metric} share game conditions. Pricing or acceptance may differ; no restriction is inferred.`});
 for(const e of exact){
  if(!e.addedKey||!e.baseQuote||!e.quote)continue;
  const base=legs.filter(l=>contractKey(l)!==e.addedKey),a=checkExactQuote(e.baseQuote,base,e.terms,{now}),b=checkExactQuote(e.quote,legs,e.terms,{now});
  if(base.length===legs.length-1&&a.valid&&b.valid&&Math.abs(Date.parse(e.baseQuote.observedAt)-Date.parse(e.quote.observedAt))<=120000&&b.returned<=a.returned+1e-8){redundant=true;flags.push({type:'actual-zero-contribution',affected:legs.map(contractKey),logicallyCertain:false,sportsbookConfirmed:e.sourceType==='sportsbook-response',evidenceStatus:e.sourceType,explanation:'Comparable exact-ticket quotes show no extra payout for this additional selection. Under the independence model it adds risk without payout; this exact ticket is excluded.'});}
 }
 const accepted=!conflict&&!rejected&&!redundant&&exact.some(e=>e.status==='accepted'),blocked=logical.length>0||rejected||redundant;
 return {policy:COMPATIBILITY_POLICY,status:logical.length||redundant?'confirmed-redundant':rejected?'confirmed-rejected':accepted?'confirmed-accepted':conflict?'unknown':flags.some(f=>f.type==='potential-correlation')?'potentially-correlated':'unknown',blocked,logicalRedundancies:logical.length,conflictingObservations:conflict,staleObservations:related.length-current.length,fullTicketAcceptance:accepted,flags,evidence:related.map(e=>({id:e.id,scope:e.scope,status:e.status,sourceType:e.sourceType,source:e.source,observedAt:e.observedAt,current:current.includes(e)})),note:accepted?'Exact-ticket acceptance was reported; it does not establish optimal executable pricing.':conflict?'Conflicting observations require a new explicit correction.':'No current exact-ticket acceptance has been confirmed. Pair acceptance never guarantees full-ticket acceptance.'};
}
export function incrementalContribution(base,leg,{terms,evidence=[],now=Date.now()}={}){
 const full=[...base,leg],prob=ls=>ls.reduce((p,l)=>p*l.recommendation.estimatedHit/100,1),product=ls=>ls.reduce((p,l)=>p*legDecimal(l),1);
 const compatibility=evaluateCompatibility(full,{evidence,now}),q0=latestExactQuote(evidence,base,terms,{now}),q1=latestExactQuote(evidence,full,terms,{now}),a=checkExactQuote(q0,base,terms,{now}),b=checkExactQuote(q1,full,terms,{now});
 const baseCompatibility=evaluateCompatibility(base,{evidence,now});
 const unresolved=c=>c.conflictingObservations||c.status==='confirmed-rejected';
 const comparable=!unresolved(compatibility)&&!unresolved(baseCompatibility)&&a.valid&&b.valid&&Math.abs(Date.parse(q0.observedAt)-Date.parse(q1.observedAt))<=120000;
 const actualChange=comparable?b.returned-a.returned:null,logical=compatibility.flags.some(f=>f.type==='logical-implication'&&f.redundant===contractKey(leg));
 return {estimatedProbabilityChange:prob(full)-prob(base),hypotheticalPayoutChange:cashWinnings(product(full),terms)-(base.length?cashWinnings(product(base),terms):0),actualQuotedPayoutChange:actualChange,compatibilityStatus:compatibility.status,logicallyRedundant:logical,zeroActualContribution:comparable&&Math.abs(actualChange)<1e-8,dominatedUnderIndependence:comparable&&actualChange<=1e-8&&prob(full)<prob(base)&&!logical,explanation:logical?'This leg adds no distinct success condition; the independence-product decrease is not a true probability loss.':comparable?'Actual contribution uses matching, recent exact-ticket quotes under identical funding/boost terms.':'Actual contribution is unknown without comparable exact-ticket quotes for both selection sets.'};
}
// Compile observational restrictions once. The hot exact-search loop does not
// construct warnings or enumerate implication explanations on every node.
export function compileCompatibility(rows,{book,evidence=[],now=Date.now()}={}){
 const byKey=new Map(rows.map(r=>[contractKey(r),r])),exact=new Map(),pairRules=[];
 const superseded=new Set(evidence.map(e=>e.supersedes).filter(Boolean));
 const active=evidence.filter(e=>!superseded.has(e.id)&&e.legs?.every(l=>byKey.has(contractKey(l)))&&observationCurrent(e,e.legs.map(l=>byKey.get(contractKey(l))),book,now));
 for(const e of active.filter(e=>e.scope==='ticket')){
  const selected=e.legs.map(l=>byKey.get(contractKey(l)));
  if(!exact.has(e.ticketId)&&evaluateCompatibility(selected,{book,evidence,now}).blocked)exact.set(e.ticketId,new Set(selected));
 }

 const seen=new Set();
 for(const e of active.filter(e=>e.scope==='pair'&&e.pairExplicit&&e.legs.length===2)){
  if(seen.has(e.ticketId))continue;seen.add(e.ticketId);
  const pair=e.legs.map(l=>byKey.get(contractKey(l)));
  if(!evaluateCompatibility(pair,{book,evidence,now}).blocked)continue;
  const exceptions=new Set(active.filter(x=>x.scope==='ticket'&&x.status==='accepted'&&pair.every(p=>x.legs.some(l=>contractKey(l)===contractKey(p)))).map(x=>x.ticketId));
  pairRules.push({pair,exceptions});
 }
 const combo=rows.some(r=>!['PTS','REB','AST','FG3M'].includes(r.metric));
 const logicalPair=(a,b)=>samePlayer(a,b)&&((a.metric==='FG3M'&&b.metric==='PTS'&&3*a.threshold>=b.threshold)||(b.metric==='FG3M'&&a.metric==='PTS'&&3*b.threshold>=a.threshold));
 return {blocked(legs,complete=true){
  for(let i=0;i<legs.length;i++)for(let j=complete?i+1:Math.max(i+1,legs.length-1);j<legs.length;j++)if(logicalPair(legs[i],legs[j]))return true;
  if(combo&&logicalRedundancies(legs).length)return true;
  let id;
  for(const rule of pairRules)if(rule.pair.every(l=>legs.includes(l))){if(!rule.exceptions.size)return true;if(complete){id ||= ticketIdentity(legs);if(!rule.exceptions.has(id))return true;}}
  if(complete&&exact.size)for(const banned of exact.values())if(banned.size===legs.length&&legs.every(l=>banned.has(l)))return true;
  return false;
 }};
}
