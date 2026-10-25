// Interactive recommendations only. Frozen estimates and research selection stay unchanged.
import {candidateKind,DEFAULT_MIN_LEG_DECIMAL} from './leg-rankings.mjs';
import {legDecimal} from './points-math.mjs';
export {candidateKind,DEFAULT_MIN_LEG_DECIMAL};
export const EVIDENCE_POLICY='interactive-effective-10-lower-score-v1';
export const MIN_EFFECTIVE_GAMES=10;

export function interactiveEvidence(row){
 const m=row?.recommendation||{},sample=s=>Number.isInteger(s?.n)&&s.n>=0&&Number.isInteger(s.hits)&&s.hits>=0&&s.hits<=s.n;
 const known=sample(m.current)&&sample(m.prior)&&Number.isFinite(m.priorGames)&&m.priorGames>=0&&m.priorGames<=Math.min(20,m.prior.n);
 const effective=known?m.current.n+m.priorGames:null;
 const consistent=known&&(m.effectiveGames===undefined||Number.isFinite(m.effectiveGames)&&Math.abs(m.effectiveGames-effective)<1e-8);
 const range=Number.isFinite(m.estimatedHit)&&m.estimatedHit>0&&m.estimatedHit<=100&&Number.isFinite(m.lower)&&m.lower>0&&m.lower<=m.estimatedHit;
 const supported=consistent&&range&&effective>=MIN_EFFECTIVE_GAMES;
 const reason=!consistent?'History support unavailable':!range?'Model uncertainty unavailable':effective<MIN_EFFECTIVE_GAMES?`Insufficient history: ${effective} effective ${effective===1?'appearance':'appearances'}; ${MIN_EFFECTIVE_GAMES} required`:`${effective} effective appearances`;
 return {policy:EVIDENCE_POLICY,supported,effectiveGames:effective,minimumGames:MIN_EFFECTIVE_GAMES,score:range?m.lower/100:null,reason};
}

// A product of marginal lower estimates is a ranking heuristic, not a joint
// probability or a calibrated confidence interval. Never alter the source mean.
export function confidenceScore(row){return interactiveEvidence(row).score??0;}

export function rankLegs(rows,{minHit=70,minDecimal=DEFAULT_MIN_LEG_DECIMAL,payoutPace=1,target='',now=Date.now(),limit=8}={}){
 const score=row=>confidenceScore(row)*Math.min(legDecimal(row),Math.max(1,payoutPace));
 const sorted=rows.filter(r=>candidateKind(r,now)&&interactiveEvidence(r).supported&&legDecimal(r)+1e-12>=minDecimal&&(!target||r.threshold===Number(target))&&r.recommendation.estimatedHit>=minHit&&r.recommendation.edge>0)
 .sort((a,b)=>(candidateKind(a,now)==='ranked'?0:1)-(candidateKind(b,now)==='ranked'?0:1)
  ||score(b)-score(a)||confidenceScore(b)-confidenceScore(a)||b.recommendation.estimatedHit-a.recommendation.estimatedHit
  ||legDecimal(a)-legDecimal(b)||String(a.id).localeCompare(String(b.id)));
 const seen=new Set();return sorted.filter(r=>{const id=JSON.stringify([r.book||'fanduel',r.gameId,r.playerId||r.name,r.metric]);if(seen.has(id))return false;seen.add(id);return true;}).slice(0,limit);
}
