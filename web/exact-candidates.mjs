import {availabilityBlocked} from './pregame-intelligence.mjs';
// Interactive policy only. The frozen research candidate module is unchanged.
import {CORE_METRICS,contractKey,playerStatKey,deduplicateContracts,validContract} from './candidate-pool.mjs';
import {legDecimal,priceAvailable,isInPlay} from './points-math.mjs';
import {interactiveEvidence,EVIDENCE_POLICY} from './interactive-evidence.mjs';
export const EXACT_POLICY='interactive-verified-pregame-evidence-v2';
export function candidateDiagnostics(rows,{book,minHit=70,minDecimal=1.2,positiveEdge=true,metrics=CORE_METRICS,now=Date.now(),upstreamRemovedContracts=0}={}){
 const rules=[['valid',r=>{
  try{return r.book===book&&/^\d{10}$/.test(String(r.gameId))&&/^\d+$/.test(String(r.playerId||''))&&metrics.includes(r.metric)&&Number.isInteger(r.threshold)&&r.threshold>0&&!!r.id&&Number.isFinite(Date.parse(r.startsAt))&&legDecimal(r)>1;}catch{return false;}
 }],['freshPregame',r=>r.gameStatus===1&&!isInPlay(r,now)&&priceAvailable(r,now)],
 ['usableModel',r=>{const m=r.recommendation;return m?.status==='ready'&&m.eligible===true&&Number.isFinite(m.estimatedHit)&&m.estimatedHit>=0&&m.estimatedHit<=100&&Number.isFinite(m.lower)&&m.lower>=0&&m.lower<=m.estimatedHit;}],
 ['availability',r=>!availabilityBlocked(r,now)],
 ['historySupport',r=>interactiveEvidence(r).supported],
 ['hitThreshold',r=>r.recommendation?.estimatedHit>=minHit],
 ['oddsThreshold',r=>{try{return legDecimal(r)+1e-12>=minDecimal;}catch{return false;}}],
 ['positiveEdge',r=>!positiveEdge||(Number.isFinite(r.recommendation?.edge)&&r.recommendation.edge>0)]];
 const exclusionReasons=Object.fromEntries(rules.map(([key,test])=>[key,rows.filter(r=>!test(r)).length]));
 const unique=deduplicateContracts(rows),valid=unique.filter(r=>rules[0][1](r));
 let filtered=valid;const funnel={offered:rows.length+upstreamRemovedContracts,backendIdentityRetained:rows.length,unique:unique.length,valid:valid.length};
 for(const[key,test]of rules.slice(1)){filtered=filtered.filter(test);funnel[key]=filtered.length;}
 const unsupported=valid.filter(r=>rules[1][1](r)&&rules[2][1](r)&&!interactiveEvidence(r).supported);
 const evidenceExclusions=[...new Map(unsupported.map(r=>[JSON.stringify([r.gameId,r.playerId]),{gameId:r.gameId,playerId:r.playerId,name:r.name,...interactiveEvidence(r)}])).values()];
 return {candidates:filtered,diagnostics:{policy:EXACT_POLICY,evidencePolicy:EVIDENCE_POLICY,evidenceExclusions,funnel,nonpositiveEstimatedEdge:rows.filter(r=>Number.isFinite(r.recommendation?.edge)&&r.recommendation.edge<=0).length,independentExclusions:exclusionReasons,duplicateContracts:Math.max(0,rows.filter(validContract).length-unique.length),eligible:filtered.length,compatibleGroups:new Set(filtered.map(playerStatKey)).size,
  upstreamIdentityExclusions:upstreamRemovedContracts,note:'Funnel counts include any trusted-identity exclusions already made by a reused research board. Independent reasons overlap and use received observations; upstream identity exclusions are reported separately.'}};
}
export {contractKey,playerStatKey};
