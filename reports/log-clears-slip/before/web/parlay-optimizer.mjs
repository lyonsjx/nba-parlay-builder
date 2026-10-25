import {legDecimal,parlayPrice,applyProfitBoost,priceTimestamp} from './points-math.mjs';
import {ticketGoal} from './ticket-goal.mjs';
import {contractKey,playerStatKey,ticketIdentity,deduplicateContracts,eligibleCandidate,validContract} from './candidate-pool.mjs';
import {estimateJointProbability,milestoneProbability} from './joint-probability.mjs';

const compareId=(a,b)=>a.id.localeCompare(b.id);
const descending=(key)=>(a,b)=>b[key]-a[key]||compareId(a,b);
const integer=(value,min,max,label)=>{
 if(!Number.isInteger(value)||value<min||value>max)throw new Error(`${label} must be an integer from ${min} to ${max}.`);
 return value;
};
function validateLegs(legs,book){
 if(!Array.isArray(legs)||!legs.length||legs.length>8)throw new Error('A ticket needs one to eight selections.');
 const seen=new Set();
 for(const leg of legs){
  if(!validContract(leg)||leg.book!==book)throw new Error('All selections must be supported milestones from the selected sportsbook.');
  if(seen.has(playerStatKey(leg)))throw new Error('A player and stat can have only one target in each game.');
  seen.add(playerStatKey(leg));legDecimal(leg);
  const p=milestoneProbability(leg),lower=milestoneProbability(leg,'lower');
  if(lower>p)throw new Error('The lower probability bound exceeds the mean estimate.');
 }
}

export function evaluateTicket(legs,{book,stake=25,returnGoal=200,legGoal=legs?.length,boost=0,actualQuote=null,jointEstimator=estimateJointProbability}={}){
 validateLegs(legs,book);
 const goal=ticketGoal({stake,returnGoal,legGoal,boost,legs});
 if(legs.length!==goal.legGoal)throw new Error('The complete ticket must match the requested leg count.');
 const id=ticketIdentity(legs),joint=jointEstimator(legs,{book});
 if(!Number.isFinite(joint.probability)||joint.probability<0||joint.probability>1)throw new Error('The joint probability model returned an invalid estimate.');
 const combinedDecimal=parlayPrice(legs).decimal,hypotheticalReturn=goal.estimatedReturn;
 // Quotes belong to an exact selection set. Price changes are separately marked
 // for rechecking by the existing slip; those quotes are not supplied by the UI.
 const quoteMatches=!!actualQuote&&Array.isArray(actualQuote.legs)&&ticketIdentity(actualQuote.legs)===id&&actualQuote.legs.every(l=>l.book===book)&&String(actualQuote.american??'').trim()!=='';
 const quotePrice=quoteMatches?parlayPrice(legs,String(actualQuote.american)).decimal:null;
 const totalReturn=quoteMatches?goal.stake*applyProfitBoost(quotePrice,goal.boost):hypotheticalReturn;
 const warnings=[...joint.warnings];
 if(!quoteMatches)warnings.push('No actual quote for this exact ticket. Payout and expected profit are hypothetical products of individual prices; no verified positive EV is established.');
 else warnings.push('Payout uses the entered quote for this exact ticket; expected profit still relies on an unvalidated joint probability.');
 const conservativeJointHeuristic=legs.reduce((p,leg)=>p*milestoneProbability(leg,'lower'),1);
 const checked=legs.map(priceTimestamp);
 if(checked.some(stamp=>!Number.isFinite(stamp)))throw new Error('A selection has no valid price-check timestamp.');
 return {id,legs,individualProbabilities:legs.map(l=>milestoneProbability(l)),joint,
  independentProbability:joint.probability,combinedDecimal,boostedDecimal:applyProfitBoost(combinedDecimal,goal.boost),
  hypotheticalReturn,hypotheticalExpectedProfit:joint.probability*hypotheticalReturn-goal.stake,
  totalReturn,expectedProfit:joint.probability*totalReturn-goal.stake,payoutSource:quoteMatches?'quote':'hypothetical',quotedDecimal:quotePrice,
  targetMet:totalReturn+1e-8>=goal.returnGoal,shortfall:Math.max(0,goal.returnGoal-totalReturn),
  conservativeJointHeuristic,warnings,freshness:{oldestCheckedAt:new Date(Math.min(...checked)).toISOString()}};
}

// Round-robin retention across explicit search dimensions. These are search
// heuristics only: final objectives are reported separately, never blended.
function retainBeam(states,width){
 const orderings=['p','lower','value','decimal'].map(field=>[...states].sort(descending(field)));
 const seen=new Set(),result=[];
 for(let i=0;result.length<width&&i<states.length;i++)for(const ordered of orderings){
  const node=ordered[i];if(!node||seen.has(node.id))continue;
  seen.add(node.id);result.push(node);if(result.length===width)break;
 }
 return result;
}
function capPool(rows,limit){
 // Diversity across probability, lower bound, price and individual p*d avoids
 // selecting a pool consisting solely of extreme favorites or long prices.
 return retainBeam(rows.map(row=>({id:contractKey(row),row,p:milestoneProbability(row),lower:milestoneProbability(row,'lower'),
  decimal:legDecimal(row),value:milestoneProbability(row)*legDecimal(row)})),limit).map(node=>node.row)
  .sort((a,b)=>contractKey(a).localeCompare(contractKey(b)));
}

export function optimizeParlays({candidates,book,stake=25,returnGoal=200,legCount=6,boost=0,minHit=70,minDecimal=1.2,
 lockedLegs=[],poolLimit=80,beamWidth=160,resultsPerObjective=3,actualQuote=null,now=Date.now(),jointEstimator=estimateJointProbability,researchSampleLimit=0,researchSeed='shadow-v1'}={}){
 if(!Array.isArray(candidates))throw new Error('Load milestone candidates before generating combinations.');
 if(!['fanduel','bet365'].includes(book))throw new Error('Select FanDuel or bet365.');
 integer(legCount,1,8,'Leg count');integer(poolLimit,1,240,'Candidate pool limit');integer(beamWidth,4,1000,'Beam width');integer(resultsPerObjective,1,5,'Results per objective');
 if(!Number.isFinite(minHit)||minHit<0||minHit>100||!Number.isFinite(minDecimal)||minDecimal<1)throw new Error('Enter valid probability and price filters.');
 const goal=ticketGoal({stake,returnGoal,legGoal:legCount,boost});
 if(!Array.isArray(lockedLegs)||lockedLegs.length>legCount)throw new Error('Locked selections exceed the requested leg count.');
 const latest=deduplicateContracts(candidates),byId=new Map(latest.map(row=>[contractKey(row),row]));
 const locked=lockedLegs.map(leg=>byId.get(contractKey(leg))||leg);
 if(locked.length){
  validateLegs(locked,book);
  for(const leg of locked)if(!eligibleCandidate(leg,{book,minHit,minDecimal,now}))throw new Error('A locked selection fails the pregame freshness, probability, price or positive-edge filters. Refresh its market or unlock the slip.');
 }
 const eligible=latest.filter(row=>{
  if(!eligibleCandidate(row,{book,minHit,minDecimal,now}))return false;
  try{return milestoneProbability(row,'lower')<=milestoneProbability(row);}catch{return false;}
 });
 const lockedKeys=new Set(locked.map(playerStatKey));
 const available=eligible.filter(row=>!lockedKeys.has(playerStatKey(row)));
 const pool=capPool(available,poolLimit),slots=legCount-locked.length;
 let expandedStates=0,prunedStates=0;
 const root={id:ticketIdentity(locked),legs:locked,last:-1,keys:lockedKeys,p:locked.reduce((p,l)=>p*milestoneProbability(l),1),
  lower:locked.reduce((p,l)=>p*milestoneProbability(l,'lower'),1),decimal:locked.reduce((p,l)=>p*legDecimal(l),1)};
 root.value=root.p*(1+(root.decimal-1)*(1+goal.boost/100));
 let beam=[root];
 for(let depth=0;depth<slots;depth++){
  const states=[],remaining=slots-depth-1;
  for(const node of beam)for(let i=node.last+1;i<pool.length-remaining;i++){
   const row=pool[i],conflict=playerStatKey(row);if(node.keys.has(conflict))continue;
   const selected=[...node.legs,row],p=node.p*milestoneProbability(row),decimal=node.decimal*legDecimal(row);
   states.push({id:ticketIdentity(selected),legs:selected,last:i,keys:new Set([...node.keys,conflict]),p,
    lower:node.lower*milestoneProbability(row,'lower'),decimal,value:p*(1+(decimal-1)*(1+goal.boost/100))});
   expandedStates++;
  }
  if(depth===slots-1){beam=states;break;}
  beam=retainBeam(states,beamWidth);prunedStates+=Math.max(0,states.length-beam.length);
  if(!beam.length)break;
 }
 const tickets=beam.filter(node=>node.legs.length===legCount).map(node=>evaluateTicket(node.legs,{...goal,book,actualQuote,jointEstimator}));
 const feasible=tickets.filter(t=>t.targetMet);
 const bestHit=[...feasible].sort(descending('independentProbability')).slice(0,resultsPerObjective);
 const bestExpected=[...tickets].sort(descending('hypotheticalExpectedProfit')).slice(0,resultsPerObjective);
 const conservative=[...feasible].sort(descending('conservativeJointHeuristic')).slice(0,resultsPerObjective);
 const closest=[...tickets].sort((a,b)=>a.shortfall-b.shortfall||b.independentProbability-a.independentProbability||compareId(a,b))[0]||null;
 const ordered=[bestHit[0],bestExpected[0],conservative[0],...bestHit.slice(1),...bestExpected.slice(1),...conservative.slice(1),...(!feasible.length&&closest?[closest]:[])].filter(Boolean);
 const alternatives=[...new Map(ordered.map(t=>[t.id,t])).values()];
 // Research instrumentation runs only after every production objective and
 // displayed alternative is fixed. It consumes no search RNG or beam state.
 integer(researchSampleLimit,0,100,'Research sample limit');
 const shown=new Set(alternatives.map(t=>t.id));
 const hash=id=>{let h=2166136261;for(const c of researchSeed+id){h^=c.charCodeAt(0);h=Math.imul(h,16777619);}return h>>>0;};
 const researchSample=researchSampleLimit?[...tickets].filter(t=>!shown.has(t.id)).sort((a,b)=>hash(a.id)-hash(b.id)||compareId(a,b)).slice(0,researchSampleLimit):[];
 const truncatedPool=available.length>pool.length,approximate=truncatedPool||prunedStates>0;
 return {...(researchSampleLimit?{researchSample,sampling:{mechanism:'deterministic-bottom-hash-complete-v1',seed:researchSeed,cap:researchSampleLimit,eligibleCompleteTickets:tickets.length-alternatives.length}}:{}),modelId:'independence-baseline-v1',experimental:true,goal,
  status:!tickets.length?'insufficient-candidates':feasible.length?'goal-found':'goal-not-found',
  objectives:{hitProbability:bestHit,hypotheticalExpectedProfit:bestExpected,conservative},alternatives,closest,
  search:{algorithm:'multi-objective-beam-v1',poolLimit,beamWidth,inputCandidates:candidates.length,eligibleCandidates:eligible.length,
   consideredCandidates:pool.length,locked:locked.length,expandedStates,prunedStates,truncatedPool,approximate,
   evaluatedTickets:tickets.length,feasibleTickets:feasible.length},
  warnings:[...(approximate?['Bounded search: results are the best found, not guaranteed global optima.']:[]),
   'The product of individual lower bounds is a conservative ranking heuristic, not a joint credible interval.']};
}
