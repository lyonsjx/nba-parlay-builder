import {availabilityBlocked} from './pregame-intelligence.mjs';
import {priceAvailable,priceSelectable,isInPlay,legDecimal} from './points-math.mjs';

// At least 20% individual-leg profit: -500 American / 1.20 decimal.
// This is a payout preference, not another probability or a calibrated edge.
export const DEFAULT_MIN_LEG_DECIMAL=1.2;

export function candidateKind(row,now=Date.now()){
 if(availabilityBlocked(row,now))return null;
 const model=row.recommendation;
 if(model?.status!=='ready'||!Number.isFinite(model.estimatedHit)||!priceSelectable(row))return null;
 return model.eligible&&priceAvailable(row,now)&&!isInPlay(row,now)&&row.gameStatus!==3?'ranked':'reference';
}

export function balanceScore(row,payoutPace){
 // Reward useful payout only up to the remaining per-leg pace. Beyond that,
 // prefer the higher hit chance instead of chasing a larger headline price.
 return row.recommendation.estimatedHit/100*Math.min(legDecimal(row),payoutPace);
}

export function rankLegs(rows,{minHit=70,minDecimal=DEFAULT_MIN_LEG_DECIMAL,payoutPace=1,target='',now=Date.now(),limit=8}={}){
 // Apply payout and probability screens before selecting a player's target,
 // allowing a useful higher milestone to replace a negligible-return leg.
 const sorted=rows.filter(row=>candidateKind(row,now)&&legDecimal(row)+1e-12>=minDecimal&&(!target||row.threshold===Number(target))&&row.recommendation.estimatedHit>=minHit&&row.recommendation.edge>0)
 .sort((a,b)=>(candidateKind(a,now)==='ranked'?0:1)-(candidateKind(b,now)==='ranked'?0:1)
   ||(payoutPace>1?balanceScore(b,payoutPace)-balanceScore(a,payoutPace):0)
   ||b.recommendation.conservativeROI-a.recommendation.conservativeROI
   ||b.recommendation.estimatedROI-a.recommendation.estimatedROI
   ||String(a.id).localeCompare(String(b.id)));
 const seen=new Set();
 return sorted.filter(row=>{
  const id=[row.book||'fanduel',row.gameId,row.playerId||row.name,row.metric].join(':');
  if(seen.has(id))return false;seen.add(id);return true;
 }).slice(0,limit);
}
