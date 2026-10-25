import {priceAvailable} from './points-math.mjs';
export const COVERAGE_VERSION='market-coverage-v1';
const CORE=['PTS','REB','AST','FG3M'];
export function summarizeCoverage(boards,state,metadata=null,now=Date.now()){
 const profiles=new Map();if(metadata?.book===state.book&&metadata?.gameId===state.game)for(const [m,p]of Object.entries(metadata.categories||{}))if(CORE.includes(m))profiles.set(m,structuredClone(p));
 for(const b of boards){
  if(b.book!==state.book||b.game?.id!==state.game||b.season!==state.season||b.seasonType!==state.type||!CORE.includes(b.metric))continue;
  const c=b.coverage||{},old=profiles.get(b.metric);if(old&&(old.sourceEpoch||0)>(c.sourceEpoch||Date.parse(b.pricesAt)/1000||0))continue;
  const people=new Map();for(const r of b.rows||[]){const key=String(r.playerId||r.sportsbookName||r.name),p=people.get(key)||{key,name:r.name,team:r.team||r.feedTeam||'',verified:!!r.playerId,available:false};p.available||=priceAvailable(r,now);people.set(key,p);}
  profiles.set(b.metric,{...structuredClone(c),status:c.status||'unknown',loadStatus:b.status,sourceAt:c.sourceAt||b.pricesAt,sourceHash:c.sourceHash||null,players:[...people.values()],anomaly:b.coverageAnomaly,error:b.error,counts:{...c.counts,cachedPlayers:people.size,unmatchedPlayers:[...people.values()].filter(p=>!p.verified).length},reasons:c.reasons||['This response has no provider completeness evidence']});
 }
 const players=new Map(),categories=CORE.map(metric=>{
  const p=profiles.get(metric);if(p)for(const v of p.players||[]){const old=players.get(v.key);players.set(v.key,{...v,available:v.available||old?.available});}
  return {metric,loaded:p?.loadStatus==='ready'||p?.loadStatus==='loading'&&(p?.players?.length||0)>0,loading:p?.loadStatus==='loading',players:p?.counts?.cachedPlayers??p?.players?.length??null,unmatched:p?.counts?.unmatchedPlayers??null,profile:p};
 });
 const loaded=categories.filter(c=>c.loaded).length,missing=categories.filter(c=>!c.loaded).map(c=>c.metric),all=[...players.values()],offered=all.filter(p=>p.available).length,unmatched=all.filter(p=>!p.verified).length;
 let status=!all.length?'unavailable':categories.some(c=>c.profile?.status==='partial'||c.profile?.loadStatus==='error')?'partial':loaded===4&&categories.every(c=>c.profile?.providerCompletenessVerified===true)&&categories.every(c=>c.profile?.status==='complete')?'complete':'unknown';
 const dates=categories.map(c=>Date.parse(c.profile?.sourceAt)).filter(Number.isFinite),lastSuccessful=dates.length?new Date(Math.max(...dates)).toISOString():null;
 if(all.length&&!offered)status='unavailable';
 return {book:state.book,gameId:state.game,status,loaded,missing,suppliedPlayers:all.length,offeredPlayers:offered,savedOnly:all.length-offered,unmatched,teams:Object.fromEntries([...new Set(all.map(p=>p.team).filter(Boolean))].sort().map(t=>[t,all.filter(p=>p.team===t).length])),lastSuccessful,categories,players:all};
}
export function coverageText(pool){return `${pool.ready}/${pool.total} markets loaded${pool.complete?' · complete':' · incomplete'}${pool.unknown?' · '+pool.unknown+' not loaded':''}${pool.loading?' · '+pool.loading+' loading':''}${pool.failed?' · '+pool.failed+' unavailable':''}${pool.empty?' · '+pool.empty+' with no offers':''}`;}
