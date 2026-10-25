// Promotion math is isolated: production ticket funding / optimizer stay frozen.
import {optimizeExact,EXACT_VERSION} from './exact-optimizer.mjs';
import {contractKey,ticketIdentity} from './candidate-pool.mjs';
import {legDecimal,decimalOdds} from './points-math.mjs';
import {interactiveEvidence} from './interactive-evidence.mjs';
import {checkExactQuote} from './sgp-pricing.mjs';
export const BOOST_VERSION='slate-boost-exact-adapter-v1';
export function boostReturn(decimal,p){
 const base=p.stake*decimal,profit=p.stake*(decimal-1),bonus=Math.min(profit*p.boostPercent/100,p.bonusCap??Infinity);
 return {unboostedReturn:base,boostedReturn:base+bonus,incrementalBoost:bonus};
}
export function requiredDecimal(p){
 const b=p.boostPercent/100;
 return Math.max(1+1e-9,p.minOdds,1+(p.returnGoal/p.stake-1)/(1+b),p.bonusCap==null?1:(p.returnGoal-p.bonusCap)/p.stake);
}
export function rankBoost(a,b){
 const x=a.ticket,y=b.ticket;
 return y.independentProbability-x.independentProbability||y.evidenceQuality-x.evidenceQuality||x.compatibility.flags.length-y.compatibility.flags.length||y.boostedReturn-x.boostedReturn||a.gameId.localeCompare(b.gameId)||x.id.localeCompare(y.id);
}
export function optimizeBoost({promotion:p,candidates,gameId,coverageComplete,compatibilityEvidence=[],now=Date.now(),maxRuntimeMs=2000,clock=()=>performance.now(),maxBranches=128},solver=optimizeExact){
 if(p.stake>p.maxStake)throw new Error('Stake exceeds promotion maximum');
 const began=clock(),counts=p.legCounts.filter(n=>n>=p.minLegs&&n<=p.maxLegs),required=requiredDecimal(p),pending=counts.map(n=>({n,rows:candidates,locks:[]})),results=[];
 let branches=0,exhausted=true,nodes=0,best=null;
 while(pending.length){
  const left=maxRuntimeMs-(clock()-began);if(left<1||branches>=maxBranches){exhausted=false;break;}
  const part=pending.pop();
  const r=solver({candidates:part.rows,book:p.book,gameId,stake:p.stake,returnGoal:p.stake*required,legCount:part.n,boost:0,minHit:p.minHit,minDecimal:1.2,positiveEdge:true,metrics:p.markets,lockedLegs:part.locks,poolLimit:0,coverageComplete,compatibilityEvidence,now,maxRuntimeMs:Math.min(10000,left),secondary:false,clock});
  branches++;nodes+=r.search.nodes;results.push({legCount:part.n,status:r.status,search:r.search,diagnostics:r.diagnostics});
  if(r.search.completion!=='exhausted')exhausted=false;
  const t=r.primary;if(!t)continue;
  const d=t.legs.reduce((v,l)=>v*legDecimal(l),1),money=boostReturn(d,p);
  if((p.maxOdds==null||d<=p.maxOdds+1e-10)&&money.boostedReturn+1e-8>=p.returnGoal){
   const ticket={...t,id:ticketIdentity(t.legs),combinedDecimal:d,...money,hypotheticalReturn:money.boostedReturn,minIndividualHit:Math.min(...t.legs.map(l=>l.recommendation.estimatedHit)),evidenceQuality:Math.min(...t.legs.map(l=>interactiveEvidence(l).effectiveGames))};
   // No lower-product ticket in this exact-solver partition can beat its winner.
   if(!best||rankBoost({gameId,ticket},{gameId,ticket:best})<0)best=ticket;
  }else{
   // A full-ticket maximum-odds constraint failed. Disjoint first-omitted-leg
   // partitions enumerate the rest through the SAME exact solver, never a new
   // optimizer. All original probabilities and individual prices are preserved.
   const fixed=new Set(part.locks.map(contractKey)),variable=t.legs.filter(l=>!fixed.has(contractKey(l))).sort((a,b)=>contractKey(a).localeCompare(contractKey(b)));
   for(let i=0;i<variable.length;i++)pending.push({n:part.n,rows:part.rows.filter(l=>contractKey(l)!==contractKey(variable[i])),locks:[...part.locks,...variable.slice(0,i)]});
  }
 }
 return {gameId,ticket:best,status:best?'provisional':exhausted&&coverageComplete?'no-candidate':'needs-refresh',optimizerVersion:EXACT_VERSION,adapterVersion:BOOST_VERSION,modelId:'independence-baseline-v1',search:{completion:exhausted?'exhausted':'time-or-branch-limit',provenOptimal:!!best&&exhausted&&coverageComplete,provenOptimalWithinPool:!!best&&exhausted,provenInfeasible:!best&&exhausted&&coverageComplete,branches,nodes,maxRuntimeMs,durationMs:clock()-began},counts:results,coverageComplete,quoteStatus:'hypothetical',eligibility:'Provisional: promotion odds and return constraints use multiplied individual prices; exact sportsbook SGP acceptance and price still require confirmation.'};
}
export function boostQuote(q,entry,p,now=Date.now()){
 const t=entry.ticket;if(!t)return {valid:false,reason:'No current candidate'};
 if(q?.promotionVersion!==p.version||q?.bonusCap!==p.bonusCap)return {valid:false,reason:'Promotion terms changed'};
 const checked=checkExactQuote(q,t.legs,{stake:p.stake,boost:p.boostPercent,funding:'cash',bonusStakeReturned:false},{now});
 if(!checked.valid)return checked;
 const decimal=decimalOdds(q.american),money=boostReturn(decimal,p);
 const eligible=decimal+1e-10>=p.minOdds&&(p.maxOdds==null||decimal<=p.maxOdds+1e-10)&&money.boostedReturn+1e-8>=p.returnGoal;
 return {...checked,...money,returned:money.boostedReturn,expectedProfit:t.independentProbability*money.boostedReturn-p.stake,eligible,reason:eligible?'Exact ticket only; slate ranking remains provisional':'Actual quote does not meet promotion odds or return target'};
}
