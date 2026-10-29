// Compact display only. The board remains the authority for offers and estimates.
import {esc,teamLogo} from './sports-identity.mjs';
import {availabilityBlocked} from './pregame-intelligence.mjs';

export function recentAppearances(row){
 const h=row?.recentPerformances;
 if(h?.version!==1||h.available!==true||String(h.playerId)!==String(row.playerId)||String(h.gameId)!==String(row.gameId)||h.metric!==row.metric||h.season!==row.recommendation?.currentSeason||h.seasonType!==row.recommendation?.seasonType||h.asOfDate!==row.recommendation?.asOfDate)return [];
 const seen=new Set();
 return (h.games||[]).filter(g=>{
  if(!/^\d{10}$/.test(g.id)||seen.has(g.id)||g.id===String(row.gameId)||!/^\d{4}-\d{2}-\d{2}$/.test(g.date)||g.date>=h.asOfDate||typeof g.value!=='number'||!Number.isInteger(g.value)||g.value<0)return false;
  seen.add(g.id);return true;
 }).sort((a,b)=>a.date.localeCompare(b.date)||a.id.localeCompare(b.id)).slice(-5);
}
export function knownRole(row,now=Date.now()){
 const p=row?.pregame,at=Date.parse(p?.assessedAt),lineup=p?.lineup;
 if(Number.isFinite(at)&&now-at>=0&&now-at<=1200000&&lineup?.confirmed===true&&lineup.status==='Confirmed starter')return 'Starter';
 const position=String(row?.displayPosition||'').trim();
 return /^(?:[GFC](?:-[GFC])?|Guard|Forward|Center|Guard-Forward|Forward-Center)$/.test(position)?position:'';
}
export function compactAvailability(row,now=Date.now()){
 const a=row?.pregame?.availability;
 if(availabilityBlocked(row,now))return {label:'Out',kind:'out'};
 if(a?.conflict)return {label:'Availability conflict',kind:'caution'};
 const current=a?.current===true&&Date.parse(a.validUntil)>now;
 if(current&&['Out','Doubtful','Questionable','Probable'].includes(a.status))return {label:a.status,kind:a.status==='Out'?'out':'caution'};
 return null;
}
export function marketPlayerCell(row,{unit,liveMarkup='',now=Date.now()}={}){
 const recent=recentAppearances(row),role=knownRole(row,now),warning=compactAvailability(row,now),id=String(row.playerId||row.name);
 const history=recent.length?`${row.recentPerformances.season} ${unit}, oldest to newest: ${recent.map(g=>g.value).join(', ')}${row.recentPerformances.stale?'. Saved NBA history':''}`:'';
 return `<button type="button" class="market-player-cell compact-player-cell" data-market-info="${esc(id)}" ${row.playerId?`data-profile="${esc(row.playerId)}" data-profile-metric="${esc(row.metric)}" data-explorer-game="${esc(row.gameId)}" data-explorer-book="${esc(row.book)}"`:""} aria-expanded="false" aria-label="Research ${esc(row.name)}${row.team?' · '+esc(row.team):''}${history?'. '+esc(history):''}"><span class="market-player-heading">${row.team?teamLogo(row.team,{size:18}):''}<span class="points-player-name">${esc(row.name)}</span></span>${role||recent.length?`<span class="market-player-meta">${role?`<span class="market-player-role">${esc(role)}</span>`:''}${recent.length?`<span class="market-player-recent${row.recentPerformances.stale?' is-stale':''}" aria-label="${esc(history)}">${recent.map((g,i)=>`<span title="${esc(g.date+' · '+(g.opponent||'')+' · '+g.value+' '+unit+(i===recent.length-1?' · Most recent appearance':'')+(row.recentPerformances.stale?' · Saved history':''))}">${g.value}</span>`).join('')}</span>`:''}</span>`:''}${warning?`<span class="market-player-warning ${warning.kind}">${esc(warning.label)}</span>`:''}${!row.playerId?'<span class="market-player-role">Identity unverified</span>':''}${liveMarkup}</button>`;
}
