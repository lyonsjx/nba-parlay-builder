// Conditional adapter for originals outside the exact solver's four core stats.
// The exact solver, its candidate module and all model files remain unchanged.
import {optimizeExact,EXACT_VERSION} from './exact-optimizer.mjs';
import {contractKey,playerStatKey,ticketIdentity} from './candidate-pool.mjs';
import {interactiveEvidence} from './interactive-evidence.mjs';
import {legDecimal,priceAvailable} from './points-math.mjs';
import {fundedTicketGoal,cashWinnings} from './ticket-funding.mjs';
import {estimateJointProbability} from './joint-probability.mjs';
import {evaluateCompatibility} from './sgp-compatibility.mjs';
const CORE=['PTS','REB','AST','FG3M'];
export function conditionalExact(params,solver=optimizeExact){
 const external=params.lockedLegs.filter(l=>!CORE.includes(l.metric));if(!external.length)return solver(params);
 const now=params.now??Date.now(),clock=params.clock||(()=>performance.now()),began=clock(),goal=fundedTicketGoal({...params,legGoal:params.legCount}),count=params.legCount-external.length;
 if(external.some(l=>!priceAvailable(l,now)||l.gameStatus!==1||Date.parse(l.startsAt)<=now||l.recommendation?.status!=='ready'||!l.recommendation?.eligible||!interactiveEvidence(l).supported||l.book!==params.book||l.gameId!==params.gameId))throw new Error('A fixed contract needs fresh pregame evidence.');
 if(new Set(params.lockedLegs.map(playerStatKey)).size!==params.lockedLegs.length)throw new Error('Conflicting fixed player/stat thresholds.');
 const priceFactor=external.reduce((p,l)=>p*legDecimal(l),1),initialLocks=params.lockedLegs.filter(l=>CORE.includes(l.metric)),rows=params.candidates.filter(l=>CORE.includes(l.metric));
 // With a fixed external price factor F, D_core >= D_required/F is exactly
 // the original funded/boosted payout constraint. Unit-stake cash is only a
 // dimensionless search coordinate; displayed payouts always use original terms.
 const residualTarget=Math.max(1+1e-9,goal.requiredDecimal/priceFactor);
 const searchStake=Math.max(.01,Math.min(1,1e7/residualTarget));
 let primary=null,allExhausted=true,stopped=false,nodes=0,evaluated=0,invalid=0,branches=0;
 const pending=[{rows,locks:initialLocks}],seen=new Set();
 const consider=core=>{
  const legs=[...external,...core].sort((a,b)=>contractKey(a).localeCompare(contractKey(b))),compatibility=evaluateCompatibility(legs,{book:params.book,evidence:params.compatibilityEvidence,now});
  evaluated++;if(compatibility.blocked){invalid++;return false;}
  const probability=estimateJointProbability(legs).probability,decimal=legs.reduce((p,l)=>p*legDecimal(l),1),returned=cashWinnings(decimal,params);
  if(returned+1e-8<params.returnGoal)return true;
  const t={id:ticketIdentity(legs),legs,independentProbability:probability,hypotheticalReturn:returned,compatibility};
  if(!primary||probability>primary.independentProbability||probability===primary.independentProbability&&(returned<primary.hypotheticalReturn||returned===primary.hypotheticalReturn&&t.id<primary.id))primary=t;
  return true;
 };
 if(count===0){consider([]);pending.length=0;}
 while(pending.length){
  const remaining=params.maxRuntimeMs-(clock()-began);if(remaining<1||branches>=128){stopped=true;allExhausted=false;break;}
  const part=pending.pop(),signature=JSON.stringify([part.rows.map(contractKey).sort(),part.locks.map(contractKey).sort()]);if(seen.has(signature))continue;seen.add(signature);
  // Full-ticket observations involving fixed non-core legs are checked below.
  // Applying a rejection of a smaller core-only ticket to its larger extension
  // would falsely generalize that observation, so no observed rules go here.
  const r=solver({...params,candidates:part.rows,lockedLegs:part.locks,metrics:CORE,legCount:count,stake:searchStake,returnGoal:searchStake*residualTarget,boost:0,funding:'cash',bonusStakeReturned:false,compatibilityEvidence:[],secondary:false,maxRuntimeMs:Math.max(1,Math.min(remaining,params.maxRuntimeMs)),clock});
  branches++;nodes+=r.search.nodes;evaluated+=r.search.evaluatedTickets;
  if(r.search.completion!=='exhausted')allExhausted=false;
  if(!r.primary)continue;
  if(consider(r.primary.legs))continue;
  // The winning core set fails a FULL-ticket constraint. Partition all other
  // sets by the first omitted unlocked contract and ask the same exact solver
  // again. No fake sportsbook rules/quotes or modified prices are introduced.
  const fixedKeys=new Set(part.locks.map(contractKey)),variable=r.primary.legs.filter(l=>!fixedKeys.has(contractKey(l))).sort((a,b)=>contractKey(a).localeCompare(contractKey(b)));
  for(let i=0;i<variable.length;i++)pending.push({rows:part.rows.filter(l=>contractKey(l)!==contractKey(variable[i])),locks:[...part.locks,...variable.slice(0,i)]});
 }
 const exhausted=allExhausted&&!stopped,complete=params.coverageComplete!==false;
 return {primary,status:primary?(exhausted?'goal-found':'search-limit'):exhausted?'payout-unreachable':'search-limit',search:{algorithm:EXACT_VERSION,method:'Conditional exact-solver reuse with fixed non-core factors and full-ticket compatibility partitions',completion:exhausted?'exhausted':'time-or-branch-limit',nodes,evaluatedTickets:evaluated,compatibilityRejectedTickets:invalid,conditionalBranches:branches,provenOptimalWithinPool:!!primary&&exhausted,provenOptimal:!!primary&&exhausted&&complete,provenInfeasible:!primary&&exhausted&&complete,certification:primary?(exhausted?'optimal-within-loaded-pool':'approximate'):exhausted&&complete?'infeasible':'unknown',objectiveValue:primary?.independentProbability??null,scope:complete?'selected-game':'verified-markets-only',durationMs:Math.max(0,clock()-began),maxRuntimeMs:params.maxRuntimeMs,adapter:'fixed-contract-conditional-v1'}};
}
