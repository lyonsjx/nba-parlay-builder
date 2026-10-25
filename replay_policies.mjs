// Offline, outcome-blind policy comparisons; no application entry point.
import {optimizeAutomatic,prepare as prepareAutomatic} from './web/automatic-optimizer.mjs';
import {optimizeExact} from './web/exact-optimizer.mjs';
import {contractKey,ticketIdentity} from './web/candidate-pool.mjs';
import {legDecimal} from './web/points-math.mjs';
import {evaluateCompatibility} from './web/sgp-compatibility.mjs';
export const PROFILES=Object.freeze([
 {id:'archived-beam-six',engine:'archived',description:'Recorded source graph and settings, forced to this one game; not an attested original invocation'},
 {id:'exact-six-hard-target',engine:'exact',description:'Current exact six-leg solver, >=70%, >=1.20 decimal, positive edge, hard $200 target'},
 {id:'flex-soft-default',description:'Flexible 3–8, preferred 80%, target strength .75; no implicit hard floor'},
 {id:'fixed-six-soft',minLegs:6,maxLegs:6},
 {id:'flex-floor-70',hardMinHit:70},
 {id:'flex-floor-80',hardMinHit:80},
 {id:'flex-floor-90',hardMinHit:90},
 {id:'flex-no-payout-preference',targetStrength:0},
 {id:'flex-strong-payout-preference',targetStrength:1.25},
 {id:'flex-ignore-compatibility',ignoreCompatibility:true,description:'Deliberately ignores logical/scoped blocks; research comparator only'},
 {id:'flex-cap48-probability',cap:48,rank:'probability'},
 {id:'flex-cap48-conservative-return',cap:48,rank:'conservativeROI'}
]);
export function validateInput(c){
 const forbidden=new Set(['settlement','outcome','actual','finalBox','boxScore','final_games','wonLegs','missedLegs']);
 function walk(x){if(x&&typeof x==='object'){for(const [k,v] of Object.entries(x)){if(forbidden.has(k))throw Error('Postgame data forbidden in generation input');walk(v);}}}walk(c);
 const now=Date.parse(c.informationCutoff);if(!Number.isFinite(now)||!/^\d{10}$/.test(c.gameId)||!['fanduel','bet365'].includes(c.book)||!Array.isArray(c.rows)||!c.rows.length)throw Error('Invalid archived snapshot');
 for(const r of c.rows){const p=r.recommendation;if(r.gameId!==c.gameId||r.book!==c.book||!/^\d+$/.test(String(r.playerId))||Date.parse(r.startsAt)<=now||!Number.isFinite(Date.parse(r.startsAt))||r.gameStatus!==1||!p||p.asOfDate!==c.slate||!Number.isFinite(p.estimatedHit)||p.estimatedHit<=0||p.estimatedHit>=100)throw Error('Scope/model/pregame violation');for(const stamp of [r.checkedAt||r.updatedAt,r.updatedAt].filter(Boolean))if(!Number.isFinite(Date.parse(stamp))||Date.parse(stamp)>now)throw Error('Future/unknown source timestamp');legDecimal(r);}
 return now;
}
const small=l=>Object.fromEntries(['id','gameId','book','playerId','name','metric','threshold','american','decimal','checkedAt','startsAt'].map(k=>[k,l[k]]));
export function runPolicy(c,profile,{solver=optimizeAutomatic,prepare=prepareAutomatic,compatControl=null,archivedSolver=null,clockCalls=128}={}){
 const now=validateInput(c),begin=performance.now(),startedCPU=process.cpuUsage();let calls=0;const clock=()=>++calls>=clockCalls?251:0;
 const settings={book:c.book,gameId:c.gameId,stake:25,returnGoal:200,boost:0,funding:'cash',bonusStakeReturned:false,minLegs:3,maxLegs:8,preferredHit:80,targetStrength:.75,hardMinHit:null,maxRuntimeMs:250,now,clock,evidence:[],...Object.fromEntries(['minLegs','maxLegs','targetStrength','hardMinHit'].filter(k=>profile[k]!==undefined).map(k=>[k,profile[k]]))};
 const base={caseId:c.id,policyId:profile.id,inputHash:c.inputHash,contextId:c.contextId,slate:c.slate,book:c.book,gameId:c.gameId,informationCutoff:c.informationCutoff,marketCoverage:c.marketCoverage,selected:[],estimatedProbability:null,hypotheticalPayout:null,stake:25,boost:0,returnGoal:200,actualQuote:null,completeTicketOutcome:null,legsHit:null,outcomeStatus:'withheld-reserved-period',model:'product of archived marginals assuming independence; no new probability model',replayedAt:new Date().toISOString()};
 let result,ticket,rows=c.rows,eligible=null;
 try{
  compatControl?.(!profile.ignoreCompatibility);
  if(profile.ignoreCompatibility&&!compatControl)throw Error('Offline compatibility shim required');
  if(profile.engine==='archived'){
   if(!archivedSolver||!c.originalSettings)return {...base,status:'unavailable-original-provenance',searchProven:false,reason:'Exact recorded module graph or original settings unavailable; no current-code substitution',elapsedMs:performance.now()-begin};
   const s=c.originalSettings;Object.assign(base,{stake:s.stake,boost:s.boost,returnGoal:s.returnGoal});result=archivedSolver({candidates:rows,book:c.book,stake:s.stake,returnGoal:s.returnGoal,boost:s.boost,legCount:6,minHit:s.minHit,minDecimal:s.minDecimal,poolLimit:s.poolLimit,beamWidth:s.beamWidth,resultsPerObjective:1,researchSampleLimit:0,lockedLegs:[],now});ticket=result.objectives.hitProbability?.[0]||result.alternatives?.[0];eligible=result.search?.eligibleCandidates;
  }else if(profile.engine==='exact'){
   result=optimizeExact({candidates:rows,book:c.book,gameMode:'same-game',gameId:c.gameId,stake:25,returnGoal:200,legCount:6,minHit:70,minDecimal:1.2,positiveEdge:true,poolLimit:0,maxRuntimeMs:250,maxNodes:200000,now,clock,secondary:false,coverageComplete:false});ticket=result.primary;eligible=result.search.eligibleCandidates;
  }else{
   eligible=prepare(rows,settings).eligible.length;
   if(profile.cap){const es=prepare(rows,settings).eligible.map(e=>e.row);const rank=r=>profile.rank==='probability'?r.recommendation.estimatedHit/100:r.recommendation.lower/100*legDecimal(r)-1;rows=[...es].sort((a,b)=>rank(b)-rank(a)||contractKey(a).localeCompare(contractKey(b))).slice(0,profile.cap);}
   result=solver(rows,settings);ticket=result.primary;
  }
  if(ticket){if(ticket.legs.some(l=>l.book!==c.book||l.gameId!==c.gameId)||new Set(ticket.legs.map(l=>l.gameId)).size!==1)throw Error('Refusing mixed-game or mixed-book output');const selected=ticket.legs.map(small);const probability=ticket.legs.reduce((p,l)=>p*l.recommendation.estimatedHit/100,1),payout=base.stake*(1+(ticket.legs.reduce((p,l)=>p*legDecimal(l),1)-1)*(1+base.boost/100));if(!Number.isFinite(payout)||!Number.isFinite(probability))throw Error('Invalid generated score');Object.assign(base,{selected,selectionIdentity:ticketIdentity(ticket.legs),estimatedProbability:probability,hypotheticalPayout:payout,hypotheticalModelReturnFactor:probability*payout/base.stake,targetMet:payout>=base.returnGoal-1e-8,legCount:selected.length,compatibility:evaluateCompatibility(ticket.legs,{book:c.book,evidence:[],now})});}
  return {...base,status:result.status||'completed',searchProven:result.search?.proven??result.search?.provenOptimalWithinPool??false,completion:result.search?.timedOut?'deterministic-work-budget':result.search?.completion||'exhausted',search:result.search,eligibleCandidates:eligible,consideredCandidates:rows.length,candidateCap:profile.cap||null,elapsedMs:performance.now()-begin,cpuMicros:process.cpuUsage(startedCPU),clockCalls:calls,budgetMode:profile.engine==='archived'?'archived finite beam/pool bounds; process timeout safety limit':'128 logical clock checks; same deterministic work budget across policies; not 250ms wall time',originalFidelity:profile.engine==='archived'?'recorded code and settings on a forced same-game context snapshot; original call clock/scope not attested':'experimental counterfactual; not an original historical recommendation'};
 }catch(e){return {...base,status:'error',error:String(e.message),searchProven:false,elapsedMs:performance.now()-begin};}finally{compatControl?.(true);}
}
