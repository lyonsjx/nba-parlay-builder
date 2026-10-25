// Cached descriptive evidence only. No odds, model or selection mutations.
import {esc} from './sports-identity.mjs';
export const roleLabels={stable:'Stable role',possible:'Possible change',sustained:'Sustained change',insufficient:'Insufficient evidence'};
const num=v=>typeof v==='number'&&Number.isFinite(v)?v.toFixed(1):'—';
const date=v=>v?new Date(v).toLocaleString('en-CA',{timeZone:'America/Toronto'})+' ET':'Unknown';
export function rotationCard(row){
 const p=row.pregame||{},r=p.rotation||{},m=r.minutes||{},a=p.availability||{},l=p.lineup||{};
 const state=Object.hasOwn(roleLabels,r.state)?r.state:'insufficient';
 const channels={MIN:'Minutes',FGA36:'Shot attempts /36 min',FG3A36:'Three-point attempts /36 min'};
 const signals=(r.signals||[]).map(s=>`${channels[s.channel]||s.channel}: median ${num(s.recentMedian)} vs ${num(s.referenceMedian)} (${s.difference>0?'+':''}${num(s.difference)}); ${s.window} recent / 20 reference appearances`).join(' · ');
 return `<article class="rotation-player"><div class="rotation-player-top"><div><strong>${esc(row.name||'NBA '+row.playerId)}</strong><span>${esc(row.team)} · ${esc(row.gameId)}</span></div><span class="rotation-state rotation-${state}">${esc(roleLabels[state])}</span></div><p class="rotation-numbers">Last 5 <b>${num(m.last5Mean)}</b> · Last 10 <b>${num(m.last10Mean)}</b> · Season <b>${num(m.seasonMean)}</b> · Prior season <b>${num(m.priorSeasonMean)}</b> minutes</p><p class="rotation-context">Availability: ${esc(a.status||'Unknown')}${a.conflict?' (conflict)':''} · Lineup: ${esc(l.status||'Unknown')}</p><details><summary>Role evidence &amp; limits</summary><p>${esc(signals||'No supported sustained statistical shift is established by these observations.')}</p><p>${esc((r.warnings||[]).join(' '))}</p><p>Same-team appearances: ${esc(r.sameTeamAppearances??0)} · Current-season recent: ${esc(r.currentSeasonRecentAppearances??0)} · Minutes CV: ${num(m.last10CV)}. FGA / 3PA coverage: ${esc(r.coverage?.FGA??0)} / ${esc(r.coverage?.FG3A??0)} of 10 earlier appearances.</p><p>Rebound chances, potential assists and starting-history series: unavailable. Starting status above is only the current verified/projected announcement; a missing name is not a confirmed bench assignment.</p><p>History through ${esc(r.historyThrough||'unknown')} · Assessed ${esc(date(p.assessedAt))}. ${r.historyCurrent?'History cache current at assessment.':'Missing or stale history: no confident role classification.'} ${r.pregameCurrent?'Observed before tipoff.':'Not a new current pregame observation.'}</p><p>These are observed statistical changes, not confirmed coaching intent, injury causes, minutes projections or adjusted milestone probabilities.</p></details></article>`;
}
export function selectRotations(data,filter='all'){
 const rows=(data?.players||[]).filter(r=>r.gameStatus===1&&r.pregame?.rotation?.pregameCurrent===true);
 return rows.filter(r=>filter==='all'||filter==='changes'&&['possible','sustained'].includes(r.pregame.rotation.state)||filter==='insufficient'&&r.pregame.rotation.state==='insufficient');
}
export function mount(doc=globalThis.document,fetcher=globalThis.fetch){
 const container=doc?.getElementById('rotation-players');if(!container)return;
 let data=null,busy=false;const filter=doc.getElementById('rotation-filter'),status=doc.getElementById('rotation-status');
 const render=()=>{const all=selectRotations(data),rows=selectRotations(data,filter?.value||'changes'),changes=all.filter(r=>['possible','sustained'].includes(r.pregame.rotation.state)).length,insufficient=all.filter(r=>r.pregame.rotation.state==='insufficient').length;container.innerHTML=rows.length?rows.map(rotationCard).join(''):all.length?'<p>No supported changes in this view. Choose All players to inspect stable or insufficient history; missing evidence is not proof of stability.</p>':'<p>No current pregame roster evidence. Upcoming games and existing history caches populate automatically.</p>';status.textContent=`${rows.length} of ${all.length} pregame players shown · ${changes} possible/sustained · ${insufficient} insufficient. ${data?.refreshing?'Evidence refresh running · ':''}Checked ${date(data?.assessedAt)}. Statistical monitoring only.`;};
 const refresh=async()=>{if(busy||doc.visibilityState==='hidden')return;busy=true;try{const response=await fetcher('/api/pregame',{cache:'no-store'});if(!response.ok)throw Error('Cached role evidence unavailable');data=await response.json();render();}catch(e){status.textContent=e.message+'; missing data is not a stable role.';}finally{busy=false;}};
 filter?.addEventListener('change',render);doc.getElementById('health-refresh')?.addEventListener('click',refresh);refresh();
 const timer=setInterval(()=>{if(doc.visibilityState!=='hidden')refresh();},60000);return ()=>clearInterval(timer);
}
if(typeof document!=='undefined')mount();
