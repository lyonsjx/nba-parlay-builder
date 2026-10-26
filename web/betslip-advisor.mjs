import {availabilityBlocked} from './pregame-intelligence.mjs';
// Advisor orchestration only: unchanged Bayesian snapshots and exact solver.
import {contractKey,playerStatKey,ticketIdentity,deduplicateContracts} from './candidate-pool.mjs';
import {candidateDiagnostics} from './exact-candidates.mjs';
import {optimizeExact,EXACT_VERSION} from './exact-optimizer.mjs';
import {conditionalExact} from './advisor-search.mjs';
import {estimateJointProbability,JOINT_MODEL_ID} from './joint-probability.mjs';
import {legDecimal,priceAvailable,priceStatus,priceTimestamp} from './points-math.mjs';
import {fundedTicketGoal,cashWinnings} from './ticket-funding.mjs';
import {evaluateCompatibility,incrementalContribution} from './sgp-compatibility.mjs';
import {checkExactQuote,latestExactQuote} from './sgp-pricing.mjs';
import {interactiveEvidence} from './interactive-evidence.mjs';
export const ADVISOR_VERSION='betslip-advisor-v1';
const clone=x=>structuredClone(x),known=p=>Number.isFinite(p)&&p>=0&&p<=100;
const stable=v=>Array.isArray(v)?v.map(stable):v&&typeof v==='object'?Object.fromEntries(Object.keys(v).sort().filter(k=>v[k]!==undefined).map(k=>[k,stable(v[k])])):v;
export const snapshotKey=s=>JSON.stringify(stable(s));
export function validateSlip(legs){
 if(!Array.isArray(legs)||!legs.length||legs.length>8)throw new Error('Choose one to eight selections before analyzing.');
 if(new Set(legs.map(l=>l.book)).size!==1)throw new Error('Analyze one sportsbook at a time.');
 if(new Set(legs.map(l=>l.gameId)).size!==1)throw new Error('An SGP must contain selections from one game.');
 if(legs.some(l=>!['fanduel','bet365'].includes(l.book)||!/^\d{10}$/.test(String(l.gameId))||!/^\d+$/.test(String(l.playerId))||!['PTS','REB','AST','FG3M','PRA','PR','PA','RA','STL','BLK','TOV'].includes(l.metric)||!Number.isInteger(l.threshold)||l.threshold<1||l.threshold>200))throw new Error('A selection has an invalid contract.');
 if(new Set(legs.map(contractKey)).size!==legs.length)throw new Error('Remove duplicate contracts before analyzing.');
 return {gameId:legs[0].gameId,book:legs[0].book};
}
export function advisorSettings(input,legs){
 const s={minHit:70,materialPP:1,mode:'analyze',locked:[],maxRuntimeMs:4500,neighborhood:'auto',...input};
 if(!['auto','one','two'].includes(s.neighborhood)||!['analyze','unlocked','rebuild'].includes(s.mode)||!Number.isFinite(s.minHit)||s.minHit<0||s.minHit>100||!Number.isFinite(s.materialPP)||s.materialPP<0||s.materialPP>100)throw new Error('Invalid advisor preferences.');
 if(!Array.isArray(s.locked)||s.locked.length>8||s.locked.some(k=>!legs.some(l=>contractKey(l)===k))||new Set(s.locked).size!==s.locked.length)throw new Error('Invalid locked selections.');
 s.maxRuntimeMs=Math.max(1,Math.min(6000,Number(s.maxRuntimeMs)||4500));
 s.legCount=s.mode==='rebuild'?Number(s.legCount||legs.length):legs.length;
 if(!Number.isInteger(s.legCount)||s.legCount<1||s.legCount>8)throw new Error('Choose one to eight legs.');
 s.goal=fundedTicketGoal({...s,legGoal:s.legCount});
 return s;
}
function summary(legs,s,evidence,now,quote){
 const probabilities=legs.map(l=>l.recommendation?.estimatedHit),valid=probabilities.every(known);
 let decimal=null;try{decimal=legs.reduce((p,l)=>p*legDecimal(l),1);}catch{}
 const p=valid?estimateJointProbability(legs).probability:null,compatibility=evaluateCompatibility(legs,{evidence,now});
 const actualQuote=quote||latestExactQuote(evidence,legs,s,{now});
 let actual=checkExactQuote(actualQuote,legs,s,{now});
 if(compatibility.blocked||compatibility.conflictingObservations)actual={valid:false,reason:'Compatibility is unresolved or blocked'};
 if(actual.valid&&p===null)actual.expectedProfit=null;
 const returned=decimal===null?null:cashWinnings(decimal,s);
 return {identity:ticketIdentity(legs),legs,legCount:legs.length,probability:p,decimal,hypotheticalReturn:returned,targetMet:returned!==null&&returned+1e-8>=s.returnGoal,
  weakest:valid?Math.min(...probabilities)/100:null,belowFloor:probabilities.filter(v=>known(v)&&v<s.minHit).length,missingProbabilities:probabilities.filter(v=>!known(v)).length,
  supportedLegs:legs.filter(l=>interactiveEvidence(l).supported).length,uncertainLegs:legs.filter(l=>!interactiveEvidence(l).supported||l.recommendation?.evidence==='Limited').length,
  compatibility,actualQuote:actual.valid?actualQuote:null,actualPricing:actual,
  hypotheticalExpectedProfit:p===null||returned===null?null:p*returned-(s.funding==='bonus'?0:Number(s.stake)),
  pricingLabel:'Hypothetical multiplied individual prices',modelId:JOINT_MODEL_ID};
}
export function analyzeSlip({slip,settings={},candidates=[],coverage=[],evidence=[],readOnly=false,now=Date.now(),solver=optimizeExact,clock=()=>performance.now()}={}){
 const scope=validateSlip(slip.legs),s=advisorSettings(settings,slip.legs),start=clock();
 const scoped=candidates.filter(l=>l.book===scope.book&&l.gameId===scope.gameId),pool=deduplicateContracts(scoped.filter(l=>['PTS','REB','AST','FG3M'].includes(l.metric)));
 // Also assess existing non-core contracts, but replacement discovery remains core.
 const byKey=new Map([...scoped.filter(l=>!['PTS','REB','AST','FG3M'].includes(l.metric)),...pool].map(l=>[contractKey(l),l]));
 const originals=slip.legs.map(l=>byKey.has(contractKey(l))?clone(byKey.get(contractKey(l))):({...clone(l),recommendation:{status:'unavailable',eligible:false,estimatedHit:null},priceStale:true,offerUnavailable:true}));
 const original=summary(originals,s,evidence,now,slip.quoteNeedsCheck?null:slip.quoteMeta);
 if(slip.quoteNeedsCheck){original.actualPricing={valid:false,reason:'The original quote needs rechecking'};original.actualQuote=null;}
 const complete=['PTS','REB','AST','FG3M'].every(m=>coverage.some(c=>c.metric===m&&['ready','empty'].includes(c.status)));
 const eligible=readOnly?[]:candidateDiagnostics(pool,{book:scope.book,minHit:s.minHit,minDecimal:1,positiveEdge:false,now}).candidates;
 const assessment=originals.map(l=>{
  const m=l.recommendation||{},support=interactiveEvidence(l),p=m.estimatedHit;let d=null;try{d=legDecimal(l);}catch{}
  const current=priceAvailable(l,now),verified=known(p)&&m.status==='ready'&&(readOnly||current&&!l.offerUnavailable);
  const concern=original.compatibility.flags.filter(f=>f.affected.includes(contractKey(l))&&f.type!=='potential-correlation');
  const edge=known(p)&&d?p-100/d:null;
  const label=availabilityBlocked(l,now)?'Confirmed Out':l.pregame?.availability?.conflict?'Availability conflict':!verified?'Unavailable':p<s.minHit?'Below preference':concern.length||edge<=0?'Pricing concern':!support.supported||m.evidence==='Limited'||m.roleChanged?'Review':'Strong candidate';
  let removal=null;
  if(originals.length>1&&original.probability!==null&&original.decimal!==null){const less=originals.filter(r=>r!==l),part=summary(less,s,evidence,now);const quoteEvidence=original.actualPricing.valid?[...evidence,{quote:original.actualQuote}]:evidence;const contribution=incrementalContribution(less,l,{terms:s,evidence:quoteEvidence,now});removal={probability:part.probability,probabilityChange:part.probability-original.probability,hypotheticalReturn:part.hypotheticalReturn,hypotheticalPayoutChange:part.hypotheticalReturn-original.hypotheticalReturn,actualQuotedPayoutChange:contribution.actualQuotedPayoutChange===null?null:-contribution.actualQuotedPayoutChange,knownPricingRedundancy:contribution.zeroActualContribution,logicalRedundancy:contribution.logicallyRedundant,explanation:contribution.explanation};}
  return {key:contractKey(l),leg:l,label,probability:known(p)?p/100:null,breakEven:d?1/d:null,edgePP:edge,interval:known(m.lower)&&known(m.upper)?{lower:m.lower/100,upper:m.upper/100,level:m.intervalLevel||90}:null,
   history:{current:m.current,prior:m.prior,recent:m.recent,priorSeason:m.priorSeason,currentSeason:m.currentSeason,priorWeight:m.priorWeight,currentWeight:m.currentWeight},evidence:support,evidenceStrength:m.evidence||'Unavailable',freshness:readOnly?'Archived pregame':priceStatus(l,now),priceAt:l.checkedAt||l.updatedAt,compatibilityWarnings:concern,removal};
 });
 const output={version:ADVISOR_VERSION,optimizerVersion:EXACT_VERSION,modelId:JOINT_MODEL_ID,modelVersion:'season-blend-v1',analyzedAt:new Date(now).toISOString(),scope,settings:s,original,assessment,coverage,coverageComplete:complete,eligibleReplacements:eligible.length,readOnly,
  proposals:[],smallerImprovements:[],searches:[],warnings:['Independence is unvalidated for same-game tickets; same-player outcomes share minutes and game conditions.','Hypothetical returns are not executable SGP quotes and do not establish betting value.','Marginal removal calculations are descriptive, not causal. Products of marginal lower estimates are not joint confidence intervals.','The material-improvement threshold is a preference, not statistical significance.',...(!complete?['Incomplete market coverage. Recommendations and proof are limited to loaded contracts.']:[]) ]};
 if(readOnly){output.message='Read-only archived pregame evidence. No live or post-tipoff recommendations.';return output;}
 const locked=new Set(s.locked),originalKeys=new Set(originals.map(contractKey)),seen=new Map();let timedOut=false;
 const budget=()=>s.maxRuntimeMs-(clock()-start);
 function search(fixed,label,returnGoal=s.returnGoal,limit=450){
  if(budget()<5){timedOut=true;return null;}
  // Eligibility is applied to replacements first. The solver's threshold is
  // then zero so below-preference fixed originals are not silently discarded.
  const fixedKeys=new Set(fixed.map(contractKey));
  const rows=[...eligible.filter(l=>!fixedKeys.has(contractKey(l))),...fixed];
  try{
   const r=conditionalExact({candidates:rows,book:scope.book,gameId:scope.gameId,legCount:s.legCount,stake:s.stake,boost:s.boost,funding:s.funding,bonusStakeReturned:s.bonusStakeReturned,returnGoal,minHit:0,minDecimal:1,positiveEdge:false,metrics:[...new Set(['PTS','REB','AST','FG3M',...fixed.map(l=>l.metric)])],lockedLegs:fixed,coverageComplete:complete,compatibilityEvidence:evidence,now,secondary:false,maxRuntimeMs:Math.max(1,Math.min(limit,budget())),maxNodes:120000},solver);
   output.searches.push({label,status:r.status,search:r.search});
   if(r.search.completion!=='exhausted')timedOut=true;
   return r;
  }catch(error){output.searches.push({label,error:error.message});return null;}
 }
 function collect(r,kind){
  if(!r?.primary)return;
  const legs=r.primary.legs;
  if(legs.length!==s.legCount||legs.some(l=>l.book!==scope.book||l.gameId!==scope.gameId)||[...locked].some(k=>!legs.some(l=>contractKey(l)===k)))return;
  const changed=legs.filter(l=>!originalKeys.has(contractKey(l))).length;
  if(!changed&&legs.length===originals.length)return;
  const ticket=summary(legs,s,evidence,now),delta=original.probability===null?null:ticket.probability-original.probability;
  const proposal={id:ticket.identity,kind,ticket,changed,removed:originals.filter(l=>!legs.some(n=>contractKey(n)===contractKey(l))),added:legs.filter(l=>!originalKeys.has(contractKey(l))),deltaProbability:delta,deltaReturn:ticket.hypotheticalReturn-original.hypotheticalReturn,deltaWeakest:ticket.weakest===null||original.weakest===null?null:ticket.weakest-original.weakest,deltaEvidence:ticket.supportedLegs-original.supportedLegs,material:delta!==null&&delta*100+1e-9>=s.materialPP,search:r.search};
  if(!ticket.targetMet||ticket.compatibility.blocked)return;
  const previous=seen.get(proposal.id);if(!previous||proposal.changed<previous.changed)seen.set(proposal.id,proposal);
 }
 if(s.mode==='analyze'){
  if(s.neighborhood!=='two')for(let i=0;i<originals.length;i++)if(!locked.has(contractKey(originals[i])))collect(search(originals.filter((_,j)=>j!==i),'one:'+i),'one-leg');
  const material=[...seen.values()].some(p=>p.material&&p.deltaProbability>0);
  if(s.neighborhood==='two'||s.neighborhood==='auto'&&!material)for(let i=0;i<originals.length;i++)for(let j=i+1;j<originals.length;j++)if(!locked.has(contractKey(originals[i]))&&!locked.has(contractKey(originals[j]))){if(budget()<5){timedOut=true;break;}collect(search(originals.filter((_,k)=>k!==i&&k!==j),'two:'+i+','+j, s.returnGoal,180),'two-leg');}
 }else{
  // Full rebuild is an explicit mode; existing locks remain authoritative.
  collect(search(originals.filter(l=>locked.has(contractKey(l))),s.mode,s.returnGoal,Math.max(1,budget()*.65)),s.mode==='rebuild'?'full-rebuild':'unlocked');
 }
 const proposals=[...seen.values()].filter(p=>p.deltaProbability===null||p.deltaProbability>1e-12).sort((a,b)=>a.changed-b.changed||(b.deltaProbability??0)-(a.deltaProbability??0)||a.ticket.hypotheticalReturn-b.ticket.hypotheticalReturn);
 output.proposals=proposals.filter(p=>p.material||p.deltaProbability===null).slice(0,5);
 output.smallerImprovements=proposals.filter(p=>!p.material&&p.deltaProbability!==null).slice(0,3);
 const best=output.searches.filter(r=>r.search).reduce((a,r)=>Math.max(a,r.search.objectiveValue||0),0);
 // Feasibility maxima are explicitly scoped/bounded. No new payout optimizer:
 // a bounded binary search queries the same exact solver at increasing goals.
 const fixed=originals.filter(l=>locked.has(contractKey(l))),groups=new Map();
 for(const l of eligible){if(fixed.some(f=>playerStatKey(f)===playerStatKey(l)))continue;groups.set(playerStatKey(l),Math.max(groups.get(playerStatKey(l))||1,legDecimal(l)));}
 const slots=s.legCount-fixed.length,prices=[...groups.values()].sort((a,b)=>b-a),enough=slots>=0&&prices.length>=slots;
 let upper=null,bestPayout=null,payoutProof=false;
 if(enough&&fixed.every(l=>priceAvailable(l,now))){
  let d=fixed.reduce((p,l)=>p*legDecimal(l),1)*prices.slice(0,slots).reduce((p,d)=>p*d,1);if(d>1)upper=cashWinnings(d,s);
  if(upper!==null){let lo=s.funding==='bonus'?.01:Number(s.stake)+.01,hi=upper;
   for(let i=0;i<6&&budget()>80&&hi>=lo;i++){
    const target=i===0?hi:(lo+hi)/2,r=search(fixed,'payout-feasibility:'+i,target,120);
    if(r?.primary){const v=summary(r.primary.legs,s,evidence,now);bestPayout=Math.max(bestPayout??0,v.hypotheticalReturn);lo=Math.max(lo,v.hypotheticalReturn);if(Math.abs(v.hypotheticalReturn-upper)<1e-7){payoutProof=true;break;}}
    else if(r?.search?.completion==='exhausted')hi=target;else break;
   }
  }
 }
 const relevant=output.searches.filter(r=>!r.label.startsWith('payout-feasibility:'));
 const exhausted=relevant.length>0&&relevant.every(r=>r.search?.completion==='exhausted');
 output.feasibility={currentProbability:original.probability,currentHypotheticalReturn:original.hypotheticalReturn,belowFloor:original.belowFloor,eligibleReplacements:eligible.length,
  highestProbabilityFoundUnderPayout:best||null,highestHypotheticalPayoutFoundUnderFloor:bestPayout,payoutUpperBoundIgnoringCompatibility:upper,payoutMaximumProven:payoutProof&&complete,
  jointlyFeasible:best>0?true:(!enough||upper!==null&&upper+1e-8<s.returnGoal)&&complete?false:null,
  scope:s.mode==='analyze'?'Evaluated one/two-leg neighborhoods':'Available contracts with the chosen locks',note:'Highest found values are lower bounds unless the corresponding search was exhausted. Payout upper bound ignores compatibility; fixed originals may be below the replacement floor.'};
 output.searchStatus={timedOut,exhausted,evaluatedSearches:relevant.length,coverageComplete:complete,proofScope:'Each reported proof concerns only its fixed-leg candidate universe and hypothetical prices.'};
 output.message=output.proposals.length?'Review proposed changes. Your original slip is unchanged.':locked.size===originals.length&&s.legCount===originals.length?'All selections are locked. No changes proposed.':original.probability===null?'Some original probabilities are unavailable; inspect evidence and any feasible replacements.':timedOut?'No material improvement found within the search budget; no infeasibility proof.':'No improvement found under the current constraints in the evaluated neighborhoods.';
 if(!output.proposals.length&&(original.missingProbabilities||relevant.length&&relevant.every(r=>r.error))){
  const unavailable=originals.filter(l=>!candidateDiagnostics([l],{book:scope.book,minHit:0,minDecimal:1,positiveEdge:false,metrics:[l.metric],now}).candidates.length);
  const unavailableLocks=unavailable.filter(l=>locked.has(contractKey(l)));
  output.message=unavailable.length?`Analysis could not compare this slip: ${unavailable.length} selection${unavailable.length===1?' is':'s are'} missing eligible current prices, forecasts or supported history. Review the leg assessments; refresh any missing or stale markets.${unavailableLocks.length?' '+unavailableLocks.length+' of these selections are explicitly locked.':''} Your slip is unchanged.`:'No valid search completed. '+relevant[0].error;
 }
 if(originals.some(l=>!['PTS','REB','AST','FG3M'].includes(l.metric)))output.warnings.push('Fixed non-core originals use a conditional adapter around the unchanged exact solver. Full-ticket compatibility partitions share the same bounded budget. Replacement discovery remains PTS, REB, AST and FG3M.');
 return output;
}
