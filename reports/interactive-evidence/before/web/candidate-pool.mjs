import {candidateKind,DEFAULT_MIN_LEG_DECIMAL} from './leg-rankings.mjs';
import {legDecimal,priceTimestamp} from './points-math.mjs';

export const CORE_METRICS=Object.freeze(['PTS','REB','AST','FG3M']);
export const playerStatKey=row=>JSON.stringify([row.book||'fanduel',String(row.gameId),String(row.playerId||row.name),row.metric]);
export const contractKey=row=>JSON.stringify([playerStatKey(row),row.threshold]);
export const ticketIdentity=legs=>JSON.stringify(legs.map(contractKey).sort());

export function validContract(row){
 return !!row&&['fanduel','bet365'].includes(row.book)&&!!row.gameId&&!!(row.playerId||row.name)&&CORE_METRICS.includes(row.metric)&&Number.isInteger(row.threshold)&&row.threshold>0;
}
export function eligibleCandidate(row,{book,minHit=70,minDecimal=DEFAULT_MIN_LEG_DECIMAL,now=Date.now(),target=''}={}){
 if(!validContract(row)||row.book!==book||candidateKind(row,now)!=='ranked')return false;
 const m=row.recommendation;
 return m.estimatedHit>=minHit&&m.estimatedHit<=100&&m.estimatedHit>=0&&Number.isFinite(m.edge)&&m.edge>0&&legDecimal(row)+1e-12>=minDecimal&&(!target||row.threshold===Number(target));
}

// Select the newest observation BEFORE eligibility screening: an older offered
// price must never resurrect a contract that a newer snapshot suspended.
export function deduplicateContracts(rows){
 const chosen=new Map();
 const timestamp=row=>Number.isFinite(priceTimestamp(row))?priceTimestamp(row):-Infinity;
 const tie=row=>JSON.stringify([row.offerUnavailable?0:1,row.priceStale?0:1,row.recommendation?.eligible?1:0,String(row.id),JSON.stringify(row)]);
 for(const row of rows){
  if(!validContract(row))continue;
  const id=contractKey(row),previous=chosen.get(id);
  const stamp=timestamp(row),old=previous?timestamp(previous):-Infinity;
  if(!previous||stamp>old||stamp===old&&tie(row)<tie(previous))chosen.set(id,row);
 }
 return [...chosen.values()].sort((a,b)=>contractKey(a).localeCompare(contractKey(b)));
}

export function aggregateCandidates(boards,{games=[],season,seasonType,book,metrics=CORE_METRICS,minHit=70,minDecimal=DEFAULT_MIN_LEG_DECIMAL,now=Date.now(),target=''}={}){
 const current=[...boards].filter(b=>b.season===season&&b.seasonType===seasonType&&(b.book||'fanduel')===book);
 const coverage=[],rows=[];
 for(const game of games)for(const metric of metrics){
  const matching=current.filter(b=>b.game?.id===game.id&&b.metric===metric);
  const stamp=b=>Date.parse(b.pricesAt)||Math.max(0,...(b.rows||[]).map(r=>priceTimestamp(r)).filter(Number.isFinite));
  const board=matching.reduce((selected,b)=>!selected||stamp(b)>=stamp(selected)?b:selected,null);
  const status=board?.status==='ready'?'ready':board?.status==='loading'?'loading':board?.status==='error'?'error':'unknown';
  coverage.push({gameId:game.id,metric,status,empty:status==='ready'&&!board.rows?.length});
  if(status==='ready')for(const row of board.rows||[]){
   if(row.gameId!==game.id||row.metric!==metric||row.book!==book)continue;
   rows.push({...row,gameStatus:game.status===2||game.status===3?game.status:row.gameStatus,startsAt:game.startsAt||row.startsAt});
  }
 }
 const unique=deduplicateContracts(rows),ready=coverage.filter(c=>c.status==='ready').length;
 return {candidates:unique.filter(row=>eligibleCandidate(row,{book,minHit,minDecimal,now,target})),coverage,
  total:coverage.length,ready,complete:coverage.length>0&&ready===coverage.length,
  unknown:coverage.filter(c=>c.status==='unknown').length,loading:coverage.filter(c=>c.status==='loading').length,
  failed:coverage.filter(c=>c.status==='error').length,empty:coverage.filter(c=>c.empty).length};
}
