// Grouped branch-and-bound for interactive use; never imported by research.
import {candidateDiagnostics,contractKey,playerStatKey,EXACT_POLICY} from './exact-candidates.mjs';
import {legDecimal} from './points-math.mjs';
import {fundedTicketGoal,cashWinnings} from './ticket-funding.mjs';
import {milestoneProbability} from './joint-probability.mjs';
import {evaluateTicket,optimizeParlays as baselineSearch} from './parlay-optimizer.mjs';
import {EVIDENCE_POLICY} from './interactive-evidence.mjs';
import {assertSGP} from './sgp-contracts.mjs';
import {evaluateCompatibility,compileCompatibility,COMPATIBILITY_POLICY} from './sgp-compatibility.mjs';
import {latestExactQuote,checkExactQuote} from './sgp-pricing.mjs';
export const EXACT_VERSION='sgp-compatibility-branch-bound-v6';
const finite=(v,lo,hi,label)=>{if(!Number.isFinite(v)||v<lo||v>hi)throw new Error('Invalid '+label);return v;};
export function optimizeExact({candidates=[],book,strategy='standard',funding='cash',bonusStakeReturned=false,gameMode='same-game',gameId='',stake=25,returnGoal=200,legCount=6,boost=0,minHit=70,minDecimal=1.2,positiveEdge=true,metrics=['PTS','REB','AST','FG3M'],lockedLegs=[],poolLimit=0,maxRuntimeMs=10000,maxNodes=2000000,coverageComplete=true,now=Date.now(),clock=()=>performance.now(),secondary=true,upstreamRemovedContracts=0,compatibilityEvidence=[]}={}){
 if(!['standard','moonshot'].includes(strategy))throw new Error('Choose Standard or Moonshot.');
 if(!['fanduel','bet365'].includes(book)||!Array.isArray(candidates)||candidates.length>20000)throw new Error('Invalid sportsbook or candidate data');
 if(gameMode!=='same-game')throw new Error('Production optimization supports same-game parlays only.');
 if(gameMode==='same-game'&&!/^\d{10}$/.test(gameId))throw new Error('Select a matchup from tonight’s schedule before generating a same-game parlay');
 if(!Number.isInteger(legCount)||legCount<1||legCount>8)throw new Error('Choose one to eight legs');
 finite(minHit,0,100,'minimum hit');finite(minDecimal,1,100,'minimum odds');finite(maxRuntimeMs,1,10000,'runtime');finite(maxNodes,1,2000000,'node limit');
 if(!Number.isInteger(poolLimit)||poolLimit<0||poolLimit>2000||typeof positiveEdge!=='boolean')throw new Error('Invalid candidate cap or edge policy');
 const goal=fundedTicketGoal({stake,returnGoal,legGoal:legCount,boost,funding,bonusStakeReturned}),startTime=clock();
 const inScope=gameMode==='same-game'?candidates.filter(r=>r.gameId===gameId):candidates;
 const {candidates:eligible,diagnostics}=candidateDiagnostics(inScope,{book,minHit,minDecimal,positiveEdge,metrics,now,upstreamRemovedContracts});
 const byKey=new Map(eligible.map(r=>[contractKey(r),r]));
 if(!Array.isArray(lockedLegs)||lockedLegs.length>legCount)throw new Error('Too many locked selections');
 if(gameMode==='same-game'&&lockedLegs.some(l=>l.gameId!==gameId))throw new Error('All locked selections must come from the selected matchup. Choose that matchup or explicitly unlock them.');
 if(!Array.isArray(compatibilityEvidence)||compatibilityEvidence.length>1000)throw new Error('Invalid compatibility evidence snapshot');
 const compatibilityCheck=compileCompatibility(eligible,{book,evidence:compatibilityEvidence,now});
 const locked=lockedLegs.map(l=>byKey.get(contractKey(l)));
 if(locked.some(l=>!l))throw new Error('A locked contract has no fresh eligible pregame price, supported history and estimate. Refresh or explicitly unlock it.');
 const used=new Set(locked.map(playerStatKey));if(used.size!==locked.length)throw new Error('Locked selections contain conflicting player/stat thresholds');
 if(locked.some((_,i)=>compatibilityCheck.blocked(locked.slice(0,i+1),i+1===legCount)))throw new Error('Locked selections contain a logical redundancy or a current reported sportsbook restriction. Review compatibility evidence or explicitly unlock them.');
 const lockedGames=new Set(locked.map(l=>l.gameId));
 if(gameMode==='same-game'&&lockedGames.size>1)throw new Error('Same-game parlays require all locked selections to come from one matchup. Choose that matchup or explicitly unlock them.');
 const lockedGame=gameMode==='same-game'?gameId:null;
 let available=eligible.filter(r=>!used.has(playerStatKey(r))&&(!lockedGame||r.gameId===lockedGame)).sort((a,b)=>milestoneProbability(b)-milestoneProbability(a)||legDecimal(a)-legDecimal(b)||contractKey(a).localeCompare(contractKey(b)));
 const truncated=poolLimit>0&&available.length>poolLimit;if(truncated)available=available.slice(0,poolLimit);
 const groups=new Map();for(const row of available){const key=playerStatKey(row);if(!groups.has(key))groups.set(key,[]);groups.get(key).push(row);}
 const choices=[...groups.entries()].map(([key,rows])=>({key,rows,p:Math.max(...rows.map(r=>Math.log(milestoneProbability(r)))),d:Math.max(...rows.map(r=>Math.log(legDecimal(r))))})).sort((a,b)=>b.p-a.p||a.key.localeCompare(b.key));
 const slots=legCount-locked.length,G=choices.length;
 // Partition before bounds/seeding/search, so no mixed-game ticket can become
 // an incumbent or alternative. All partitions share one execution allowance.
 const partitions=new Map();
 {
  if(lockedGame)partitions.set(lockedGame,[]);
  for(const g of choices){const id=g.rows[0].gameId;if(!partitions.has(id))partitions.set(id,[]);partitions.get(id).push(g);}
 }
 const searches=[...partitions].map(([gameId,choices])=>{
  const G=choices.length;
  // Independent admissible log-mean and log-price suffix bounds; both stay within one game.
  const pBounds=Array.from({length:G+1},()=>new Float64Array(slots+1).fill(-Infinity));
  const dBounds=Array.from({length:G+1},()=>new Float64Array(slots+1).fill(-Infinity));
  for(let i=G;i>=0;i--){pBounds[i][0]=dBounds[i][0]=0;if(i<G)for(let k=1;k<=slots;k++){pBounds[i][k]=Math.max(pBounds[i+1][k],choices[i].p+pBounds[i+1][k-1]);dBounds[i][k]=Math.max(dBounds[i+1][k],choices[i].d+dBounds[i+1][k-1]);}}
  return {gameId,choices,G,pBounds,dBounds};
 }).sort((a,b)=>b.pBounds[0][slots]-a.pBounds[0][slots]||a.gameId.localeCompare(b.gameId));
 const lp=locked.reduce((v,r)=>v+Math.log(milestoneProbability(r)),0),ld=locked.reduce((v,r)=>v+Math.log(legDecimal(r)),0);
 // The original payout comparison tolerates 1e-8 currency units. Bounds are
 // deliberately conservative; final feasibility always uses the original formula.
 const required=Math.log(Math.max(1,goal.requiredDecimal-1e-8/goal.stake/(1+goal.boost/100)));
 let compatibilityPruned=0,compatibilityRejectedTickets=0;
 let primary=null,bestLog=-Infinity,visited=0,completeTickets=0,feasibleTickets=0,prunedProbability=0,prunedPayout=0,stopped=null,ev=null,lower=null;
 // Equal mean products prefer the smallest qualifying hypothetical payout, then canonical identity.
 const objectiveTie=(a,b)=>a.hypotheticalReturn-b.hypotheticalReturn||a.id.localeCompare(b.id);
 const consider=legs=>{
  assertSGP(legs,{book,gameId,legCount,lockedLegs});
  completeTickets++;if(compatibilityCheck.blocked(legs)){compatibilityRejectedTickets++;return;}const canonical=[...legs].sort((a,b)=>contractKey(a).localeCompare(contractKey(b))),t=evaluateTicket(canonical,{...goal,returnGoal:goal.returnGoal+(funding==='bonus'?goal.stake:0),book});
  if(funding==='bonus'){
   const returned=cashWinnings(t.combinedDecimal,goal);Object.assign(t,{funding,bonusStakeReturned,hypotheticalReturn:returned,totalReturn:returned,hypotheticalExpectedProfit:t.independentProbability*returned,expectedProfit:t.independentProbability*returned,targetMet:returned+1e-8>=goal.returnGoal,shortfall:Math.max(0,goal.returnGoal-returned),cashOutlay:0});
   t.warnings.push('Free-bet cash winnings use the selected stake-return terms. No cash stake is deducted; bonus-credit opportunity cost is not modeled. Check the offer’s eligibility and final SGP quote.');
  }
  if(!t.targetMet)return;feasibleTickets++;
  const log=canonical.reduce((v,l)=>v+Math.log(milestoneProbability(l)),0);
  if(!primary||t.independentProbability>primary.independentProbability||t.independentProbability===primary.independentProbability&&objectiveTie(t,primary)<0){primary=t;bestLog=log;}
  if(!ev||t.hypotheticalExpectedProfit>ev.hypotheticalExpectedProfit||t.hypotheticalExpectedProfit===ev.hypotheticalExpectedProfit&&objectiveTie(t,ev)<0)ev=t;
  if(!lower||t.conservativeJointHeuristic>lower.conservativeJointHeuristic||t.conservativeJointHeuristic===lower.conservativeJointHeuristic&&objectiveTie(t,lower)<0)lower=t;
 };
 const selected=[...locked];
 function visit(search,first,k,logP,logD){
  const {choices,G,pBounds,dBounds}=search;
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
   for(const row of choices[i].rows){selected.push(row);if(compatibilityCheck.blocked(selected,false)){compatibilityPruned++;selected.pop();continue;}visit(search,i+1,k-1,logP+Math.log(milestoneProbability(row)),logD+Math.log(legDecimal(row)));selected.pop();if(stopped)break;}
  }
 }
 for(const search of searches.filter(s=>s.G>=slots)){
  // Always establish a feasible high-price incumbent when one exists: choosing
  // the maximum-priced contract in each of the top-priced groups maximizes
  // the attainable payout for this exact leg count, including the locks.
  const maxPrices=search.choices.map(g=>[...g.rows].sort((a,b)=>legDecimal(b)-legDecimal(a)||contractKey(a).localeCompare(contractKey(b)))[0]).sort((a,b)=>legDecimal(b)-legDecimal(a)||contractKey(a).localeCompare(contractKey(b))).slice(0,slots);
  consider([...locked,...maxPrices]);consider([...locked,...search.choices.slice(0,slots).map(g=>g.rows[0])]);
 }
 for(const search of searches){if(stopped)break;if(search.G>=slots)visit(search,0,slots,lp,ld);}
 // Secondary objectives are bounded best-found comparisons. They never affect
 // the primary incumbent, its bounds, traversal, proof, or execution allowance.
 if(secondary&&funding==='cash'&&!stopped&&primary&&positiveEdge&&clock()-startTime<maxRuntimeMs-500){
  // A bounded secondary search in the winning matchup; visited-ticket
  // alternatives above may also come from other games, each internally SGP.
  const secondaryRows=[...locked,...available].filter(l=>l.gameId===gameId);
  const alternatives=baselineSearch({candidates:secondaryRows,book,stake,returnGoal,legCount,boost,minHit,minDecimal,lockedLegs:locked,poolLimit:48,beamWidth:24,resultsPerObjective:1,now});
  for(const t of alternatives.alternatives.filter(t=>t.targetMet&&!compatibilityCheck.blocked(t.legs))){
   if(!ev||t.hypotheticalExpectedProfit>ev.hypotheticalExpectedProfit)ev=t;
   if(!lower||t.conservativeJointHeuristic>lower.conservativeJointHeuristic)lower=t;
  }
 }
 const exhausted=!stopped,withinPool=exhausted&&!!primary,fullScope=coverageComplete&&!truncated;
 const rootLogUpper=searches.reduce((v,s)=>Math.max(v,lp+s.pBounds[0][slots]),-Infinity);
 const rootUpper=Math.min(1,Math.exp(rootLogUpper)*(1+1e-12)+1e-15);
 const maxCompatibleGroups=searches.reduce((v,s)=>Math.max(v,s.G+locked.length),0);
 const status=primary?(stopped?'search-limit':'goal-found'):eligible.length===0?(candidates.length?'no-eligible-candidates':'no-offers'):eligible.length<legCount?'insufficient-candidates':G<slots?'insufficient-compatible-groups':maxCompatibleGroups<legCount?'insufficient-same-game-groups':stopped?'search-limit':'payout-unreachable';
 const alternatives=[...new Map([ev,lower].filter(t=>t&&t.id!==primary?.id).map(t=>[t.id,t])).values()];
 for(const t of [primary,...alternatives,ev,lower].filter(Boolean)){assertSGP(t.legs,{book,gameId,legCount,lockedLegs});t.compatibility=evaluateCompatibility(t.legs,{book,evidence:compatibilityEvidence,now});t.actualQuote=t.compatibility.status==='confirmed-rejected'||t.compatibility.conflictingObservations?null:latestExactQuote(compatibilityEvidence,t.legs,goal,{now});t.actualPricing=checkExactQuote(t.actualQuote,t.legs,goal,{now});}
 return {optimizerVersion:EXACT_VERSION,strategy,selectionPolicyVersion:EXACT_POLICY,evidencePolicy:EVIDENCE_POLICY,compatibilityPolicy:COMPATIBILITY_POLICY,modelId:'independence-baseline-v1',gameMode,gameId:gameMode==='same-game'?gameId:null,goal,primary,alternatives,
  objectives:{hitProbability:primary?[primary]:[],hypotheticalExpectedProfit:ev?[ev]:[],conservative:lower?[lower]:[]},status,diagnostics,
  search:{method:'Grouped branch-and-bound with admissible suffix bounds',algorithm:EXACT_VERSION,gameMode,gameId:gameMode==='same-game'?gameId:null,gamesConsidered:searches.length,lockedGame:lockedGame||null,maxCompatibleGroups,objective:'maximize product of individual mean probabilities (independence baseline) subject to supported history, '+(gameMode==='same-game'?'the selected matchup, ':'')+'scoped compatibility constraints, exact leg count and multiplied-price return',
   inputCandidates:candidates.length,eligibleCandidates:eligible.length,consideredCandidates:available.length+locked.length,compatibleGroups:G+locked.length,locked:locked.length,poolLimit,truncatedPool:truncated,
   nodes:visited,evaluatedTickets:completeTickets,feasibleTickets,prunedProbability,prunedPayout,compatibilityPruned,compatibilityRejectedTickets,durationMs:Math.max(0,clock()-startTime),maxRuntimeMs,maxNodes,
   certification:primary?(withinPool?(fullScope?'proven-optimal':'optimal-within-loaded-pool'):'approximate'):(exhausted&&fullScope?'infeasible':'unknown'),
   completion:stopped||'exhausted',provenOptimal:withinPool&&fullScope,provenOptimalWithinPool:withinPool,provenInfeasible:exhausted&&!primary&&fullScope,
   scope:truncated?'capped-verified-pool':coverageComplete?(gameMode==='same-game'?'selected-game':'full-verified-slate'):'verified-markets-only',objectiveValue:primary?.independentProbability??null,logObjective:primary&&Number.isFinite(bestLog)?bestLog:null,
   scoreUpperBound:primary&&exhausted?primary.independentProbability:rootUpper,absoluteScoreGap:primary?(exhausted?0:Math.max(0,rootUpper-primary.independentProbability)):null,
   approximate:!!stopped||truncated||!coverageComplete,secondary:'Best found; bounded/visited-ticket alternatives. No secondary optimality certification.'},
  warnings:['Optimality concerns the product of mean probabilities within the eligible same-game pool and hypothetical multiplied individual prices only. It is not proof of the highest real win probability. Actual SGP pricing and real-world dependence are unknown.',
   'The product of individual lower estimates is a heuristic, not a validated joint confidence interval.',...(!coverageComplete?['Market coverage is incomplete; proof applies only to the loaded candidate set.']:[]),...(truncated?['Candidate cap applied; proof is limited to the capped pool.']:[])]};
}
