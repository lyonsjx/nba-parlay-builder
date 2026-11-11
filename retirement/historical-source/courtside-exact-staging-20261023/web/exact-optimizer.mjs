// Grouped branch-and-bound for interactive use; never imported by research.
import {candidateDiagnostics,contractKey,playerStatKey,EXACT_POLICY} from './exact-candidates.mjs';
import {legDecimal} from './points-math.mjs';
import {ticketGoal} from './ticket-goal.mjs';
import {milestoneProbability} from './joint-probability.mjs';
import {evaluateTicket,optimizeParlays as baselineSearch} from './parlay-optimizer.mjs';
export const EXACT_VERSION='independent-group-branch-bound-v1';
const finite=(v,lo,hi,label)=>{if(!Number.isFinite(v)||v<lo||v>hi)throw new Error('Invalid '+label);return v;};
export function optimizeExact({candidates=[],book,stake=25,returnGoal=200,legCount=6,boost=0,minHit=70,minDecimal=1.2,positiveEdge=true,metrics=['PTS','REB','AST','FG3M'],lockedLegs=[],poolLimit=0,maxRuntimeMs=10000,maxNodes=2000000,coverageComplete=true,now=Date.now(),clock=()=>performance.now(),secondary=true,upstreamRemovedContracts=0}={}){
 if(!['fanduel','bet365'].includes(book)||!Array.isArray(candidates)||candidates.length>20000)throw new Error('Invalid sportsbook or candidate data');
 if(!Number.isInteger(legCount)||legCount<1||legCount>8)throw new Error('Choose one to eight legs');
 finite(minHit,0,100,'minimum hit');finite(minDecimal,1,100,'minimum odds');finite(maxRuntimeMs,1,10000,'runtime');finite(maxNodes,1,2000000,'node limit');
 if(!Number.isInteger(poolLimit)||poolLimit<0||poolLimit>2000||typeof positiveEdge!=='boolean')throw new Error('Invalid candidate cap or edge policy');
 const goal=ticketGoal({stake,returnGoal,legGoal:legCount,boost}),startTime=clock();
 const {candidates:eligible,diagnostics}=candidateDiagnostics(candidates,{book,minHit,minDecimal,positiveEdge,metrics,now,upstreamRemovedContracts});
 const byKey=new Map(eligible.map(r=>[contractKey(r),r]));
 if(!Array.isArray(lockedLegs)||lockedLegs.length>legCount)throw new Error('Too many locked selections');
 const locked=lockedLegs.map(l=>byKey.get(contractKey(l)));
 if(locked.some(l=>!l))throw new Error('A locked contract has no fresh eligible pregame price and estimate. Refresh or explicitly unlock it.');
 const used=new Set(locked.map(playerStatKey));if(used.size!==locked.length)throw new Error('Locked selections contain conflicting player/stat thresholds');
 let available=eligible.filter(r=>!used.has(playerStatKey(r))).sort((a,b)=>milestoneProbability(b)-milestoneProbability(a)||legDecimal(b)-legDecimal(a)||contractKey(a).localeCompare(contractKey(b)));
 const truncated=poolLimit>0&&available.length>poolLimit;if(truncated)available=available.slice(0,poolLimit);
 const groups=new Map();for(const row of available){const key=playerStatKey(row);if(!groups.has(key))groups.set(key,[]);groups.get(key).push(row);}
 const choices=[...groups.entries()].map(([key,rows])=>({key,rows,p:Math.max(...rows.map(r=>Math.log(milestoneProbability(r)))),d:Math.max(...rows.map(r=>Math.log(legDecimal(r))))})).sort((a,b)=>b.p-a.p||a.key.localeCompare(b.key));
 const slots=legCount-locked.length,G=choices.length;
 // Separate relaxed bounds for probability and payout; each group contributes at most once.
 const pBounds=Array.from({length:G+1},()=>new Float64Array(slots+1).fill(-Infinity));
 const dBounds=Array.from({length:G+1},()=>new Float64Array(slots+1).fill(-Infinity));
 for(let i=G;i>=0;i--){pBounds[i][0]=dBounds[i][0]=0;if(i<G)for(let k=1;k<=slots;k++){pBounds[i][k]=Math.max(pBounds[i+1][k],choices[i].p+pBounds[i+1][k-1]);dBounds[i][k]=Math.max(dBounds[i+1][k],choices[i].d+dBounds[i+1][k-1]);}}
 const lp=locked.reduce((v,r)=>v+Math.log(milestoneProbability(r)),0),ld=locked.reduce((v,r)=>v+Math.log(legDecimal(r)),0);
 // The original payout comparison tolerates 1e-8 currency units. Bounds are
 // deliberately conservative; final feasibility always uses the original formula.
 const required=Math.log(Math.max(1,goal.requiredDecimal-1e-8/goal.stake/(1+goal.boost/100)));
 let primary=null,bestLog=-Infinity,visited=0,completeTickets=0,feasibleTickets=0,prunedProbability=0,prunedPayout=0,stopped=null,ev=null,lower=null;
 const objectiveTie=(a,b)=>a.id.localeCompare(b.id);
 const consider=legs=>{
  completeTickets++;const canonical=[...legs].sort((a,b)=>contractKey(a).localeCompare(contractKey(b))),t=evaluateTicket(canonical,{...goal,book});if(!t.targetMet)return;feasibleTickets++;
  const log=canonical.reduce((v,l)=>v+Math.log(milestoneProbability(l)),0);
  if(!primary||t.independentProbability>primary.independentProbability||t.independentProbability===primary.independentProbability&&objectiveTie(t,primary)<0){primary=t;bestLog=log;}
  if(!ev||t.hypotheticalExpectedProfit>ev.hypotheticalExpectedProfit||t.hypotheticalExpectedProfit===ev.hypotheticalExpectedProfit&&objectiveTie(t,ev)<0)ev=t;
  if(!lower||t.conservativeJointHeuristic>lower.conservativeJointHeuristic||t.conservativeJointHeuristic===lower.conservativeJointHeuristic&&objectiveTie(t,lower)<0)lower=t;
 };
 const selected=[...locked];
 function visit(first,k,logP,logD){
  if(stopped)return;
  if(++visited>maxNodes){stopped='node-limit';return;}
  if((visited===1||visited%64===0)&&clock()-startTime>=maxRuntimeMs){stopped='time-limit';return;}
  if(!k){consider([...selected]);return;}
  if(G-first<k)return;
  if(logD+dBounds[first][k]<required-1e-12){prunedPayout++;return;}
  if(primary&&logP+pBounds[first][k]<bestLog-1e-12){prunedProbability++;return;}
  for(let i=first;i<=G-k&&!stopped;i++){
   if(primary&&logP+pBounds[i][k]<bestLog-1e-12){prunedProbability++;break;}
   if(logD+dBounds[i][k]<required-1e-12){prunedPayout++;continue;}
   for(const row of choices[i].rows){selected.push(row);visit(i+1,k-1,logP+Math.log(milestoneProbability(row)),logD+Math.log(legDecimal(row)));selected.pop();if(stopped)break;}
  }
 }
 if(eligible.length>=legCount&&G>=slots){
  // Always establish a feasible high-price incumbent when one exists: choosing
  // the maximum-priced contract in each of the top-priced groups maximizes
  // the attainable payout for this exact leg count, including the locks.
  const maxPrices=choices.map(g=>[...g.rows].sort((a,b)=>legDecimal(b)-legDecimal(a)||contractKey(a).localeCompare(contractKey(b)))[0]).sort((a,b)=>legDecimal(b)-legDecimal(a)||contractKey(a).localeCompare(contractKey(b))).slice(0,slots);
  consider([...locked,...maxPrices]);consider([...locked,...choices.slice(0,slots).map(g=>g.rows[0])]);
  visit(0,slots,lp,ld);
 }
 // Secondary objectives are bounded best-found comparisons. They never affect
 // the primary incumbent, its bounds, traversal, proof, or execution allowance.
 if(secondary&&!stopped&&primary&&positiveEdge&&clock()-startTime<maxRuntimeMs-500){
  const alternatives=baselineSearch({candidates:eligible,book,stake,returnGoal,legCount,boost,minHit,minDecimal,lockedLegs:locked,poolLimit:48,beamWidth:24,resultsPerObjective:1,now});
  for(const t of alternatives.alternatives.filter(t=>t.targetMet)){
   if(!ev||t.hypotheticalExpectedProfit>ev.hypotheticalExpectedProfit)ev=t;
   if(!lower||t.conservativeJointHeuristic>lower.conservativeJointHeuristic)lower=t;
  }
 }
 const exhausted=!stopped,withinPool=exhausted&&!!primary,fullScope=coverageComplete&&!truncated;
 const rootUpper=Math.min(1,Math.exp(lp+(pBounds[0]?.[slots]??-Infinity))*(1+1e-12)+1e-15);
 const status=primary?(stopped?'search-limit':'goal-found'):eligible.length===0?(candidates.length?'no-eligible-candidates':'no-offers'):eligible.length<legCount?'insufficient-candidates':G<slots?'insufficient-compatible-groups':stopped?'search-limit':'payout-unreachable';
 const alternatives=[...new Map([ev,lower].filter(t=>t&&t.id!==primary?.id).map(t=>[t.id,t])).values()];
 return {optimizerVersion:EXACT_VERSION,selectionPolicyVersion:EXACT_POLICY,modelId:'independence-baseline-v1',goal,primary,alternatives,
  objectives:{hitProbability:primary?[primary]:[],hypotheticalExpectedProfit:ev?[ev]:[],conservative:lower?[lower]:[]},status,diagnostics,
  search:{method:'Grouped branch-and-bound with admissible suffix bounds',algorithm:EXACT_VERSION,objective:'maximize sum(log Bayesian hit probability) subject to exact leg count and multiplied-price return',
   inputCandidates:candidates.length,eligibleCandidates:eligible.length,consideredCandidates:available.length+locked.length,compatibleGroups:G+locked.length,locked:locked.length,poolLimit,truncatedPool:truncated,
   nodes:visited,evaluatedTickets:completeTickets,feasibleTickets,prunedProbability,prunedPayout,durationMs:Math.max(0,clock()-startTime),maxRuntimeMs,maxNodes,
   completion:stopped||'exhausted',provenOptimal:withinPool&&fullScope,provenOptimalWithinPool:withinPool,provenInfeasible:exhausted&&!primary&&fullScope,
   scope:truncated?'capped-verified-pool':coverageComplete?'full-verified-slate':'verified-markets-only',objectiveValue:primary?.independentProbability??null,logObjective:primary&&Number.isFinite(bestLog)?bestLog:null,
   probabilityUpperBound:primary&&exhausted?primary.independentProbability:rootUpper,absoluteProbabilityGap:primary?(exhausted?0:Math.max(0,rootUpper-primary.independentProbability)):null,
   approximate:!!stopped||truncated||!coverageComplete,secondary:'Best found; bounded/visited-ticket alternatives. No secondary optimality certification.'},
  warnings:['Optimality concerns the independence model and hypothetical multiplied individual prices only. Actual SGP pricing and real-world dependence are unknown.',
   'The product of individual lower estimates is a heuristic, not a validated joint confidence interval.',...(!coverageComplete?['Market coverage is incomplete; no full-slate optimum is established.']:[]),...(truncated?['Candidate cap applied; proof is limited to the capped pool.']:[])]};
}
