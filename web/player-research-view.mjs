import {esc,playerAvatar} from './sports-identity.mjs';
import {METRICS,selectWindow,summary,displayPriceState} from './player-explorer.mjs';
import {formatAmerican} from './points-math.mjs';
const units={PTS:'PTS',REB:'REB',AST:'AST',FG3M:'3PM'};
export const number=(v,d=1)=>Number.isFinite(v)?v.toFixed(d):'—';
export const selectedMarket=(profile,selection)=>profile?.markets?.find(r=>r.metric===selection.metric&&r.threshold===selection.target)||null;
export const selectionLabel=s=>s.target?`${s.target}+ ${units[s.metric]||s.metric}`:METRICS[s.metric];
export function availableAction(row,profile,game,now=Date.now()){
 if(!row)return 'Choose an offered milestone.';
 if(profile?.identityStatus!=='verified')return 'Player identity is not verified.';
 if(displayPriceState(row,game,now)!=='current'||game?.status!==1||!(Date.parse(game.startsAt)>now))return 'A fresh pregame offer is required. Saved prices are for reference.';
 const a=profile.pregame?.availability||row.pregame?.availability;
 if(a?.conflict)return 'Availability reports conflict; check the current report.';
 if(a?.confirmedUnavailable&&Date.parse(a.blockedUntil)>now||a?.current&&a.status==='Out'&&Date.parse(a.validUntil)>now)return 'This player is ruled out.';
 return '';
}
export function initialSelection(profile,metric,target){
 return {metric:METRICS[metric]?metric:'PTS',target:Number.isInteger(Number(target))&&Number(target)>0&&Number(target)<=150?Number(target):null};
}
const sampleOptions=[['current','This season'],['5','Last 5'],['10','Last 10'],['20','Last 20'],['previous','Last season']];
function chips(values,attribute,selected,label){return `<div class="research-chips" role="group" aria-label="${esc(label)}">${values.map(([value,text])=>`<button type="button" ${attribute}="${esc(value)}" aria-pressed="${String(value)===String(selected)}">${esc(text)}</button>`).join('')}</div>`;}
function hitText(games,metric,target){const s=summary(games,metric,target);return target&&s.n?`${s.hits}/${s.n} · ${number(s.hitRate,0)}%`:target?'No appearances':'Choose milestone';}
export function historyChart(games,metric,target){
 if(!games.length)return '<p class="research-empty">No completed appearances in this sample.</p>';
 const gs=[...games].reverse(),max=Math.max(1,target||0,...gs.map(g=>g[metric]))*1.18,width=360,bottom=124,step=320/gs.length,y=v=>bottom-v/max*100;
 return `<svg class="research-chart" viewBox="0 0 360 150" role="img" aria-label="${esc(METRICS[metric])} in ${gs.length} earlier appearances${target?`, dashed line at ${target}`:''}. Exact results and minutes in the game log below."><text x="0" y="18">${number(max,0)}</text><text x="14" y="126">0</text>${target?`<line x1="32" x2="355" y1="${y(target)}" y2="${y(target)}" stroke="currentColor" stroke-dasharray="5 4"/><text x="355" y="${Math.max(12,y(target)-5)}" text-anchor="end">${target}+</text>`:''}${gs.map((g,i)=>`<rect x="${32+i*step+2}" y="${y(g[metric])}" width="${Math.max(2,step-5)}" height="${Math.max(1,bottom-y(g[metric]))}" rx="3" class="${target&&g[metric]>=target?'research-hit':'research-below'}"><title>${esc(g.date+' · '+g[metric]+' '+units[metric]+' · '+number(g.MIN)+' minutes')}</title></rect>`).join('')}<text x="32" y="145">${esc(gs[0].date.slice(5))}</text><text x="355" y="145" text-anchor="end">${esc(gs.at(-1).date.slice(5))}</text></svg>`;
}
export function contextHTML(profile){
 const a=profile.pregame?.availability,role=profile.role||{},now=Date.now(),current=a?.current&&Date.parse(a.validUntil)>now;
 const availability=a?.confirmedUnavailable&&Date.parse(a.blockedUntil)>now?'Ruled out':a?.conflict?'Conflicting reports':current?a.status:'Not confirmed';
 const c=summary(profile.current,'MIN',0),p=summary(profile.previous,'MIN',0),warnings=(role.warnings||[]).filter(x=>!/^Fewer than five|Limited recent/.test(x));
 return `<section class="research-context-card"><h3>What matters tonight</h3><p><strong>Availability: ${esc(availability)}.</strong> ${!current?'An absent or old designation does not confirm participation.':''}</p><p>Minutes: <strong>${number(c.mean)}</strong> this season (${c.n} games) · <strong>${number(p.mean)}</strong> last season (${p.n} games).</p>${warnings.map(w=>`<p>${esc(w)}</p>`).join('')}${profile.current.length<5?`<p>Only ${profile.current.length} current-season appearances. A short streak is limited evidence.</p>`:''}<p class="research-muted">Minutes and role observations are descriptive; teammate absences do not automatically adjust these estimates.</p></section>`;
}
export function profileHTML(profile,selection,data,{index=0,sample='current',compact=false,locked=false}={}){
 const row=selectedMarket(profile,selection),games=selectWindow(profile,sample),state=row?displayPriceState(row,data.game):'unavailable';
 const prices=(profile.markets||[]).filter(r=>r.metric===selection.metric).sort((a,b)=>a.threshold-b.threshold);
 const stamp=row?.priceAt?new Date(row.priceAt):null,age=stamp&&Number.isFinite(+stamp)?Math.max(0,Math.floor((Date.now()-stamp)/60000)):null;
 const historySaved=profile.historySources?.some(s=>s.stale||!s.available);
 return `<article class="pe-profile research-player${compact?' research-compact':''}" data-player-id="${esc(profile.id)}" data-research-index="${index}">
 ${compact?`<div class="research-player-heading">${playerAvatar(profile,{size:36,priority:true})}<div><h2>${esc(profile.name)}</h2><p>${esc(profile.team||'Team unverified')}${profile.opponent?' · vs '+esc(profile.opponent):' · Not associated with this matchup'}</p></div></div>`:''}
 <div class="research-contract"><strong>${esc(selectionLabel(selection))}</strong><span>${row?esc(formatAmerican(row.american)):'Choose milestone'}</span></div><p class="research-price-age">${data.book==='bet365'?'bet365':'FanDuel'} · ${row?state==='current'?`Price checked ${age==null?'at an unknown time':age===0?'less than a minute ago':age+' min ago'}`:'Saved / unavailable price · reference only':'No selected offer'}${historySaved?' · Some history is saved or missing':''}</p>
 ${locked?'<p class="research-muted">Current slip leg · unchanged until you confirm a replacement</p>':`${chips(Object.entries(METRICS),'data-research-stat',selection.metric,'Statistic')}
 ${chips(prices.map(r=>[r.threshold,`${r.threshold}+`]),'data-research-target',selection.target,'Offered milestones')}${!prices.length?'<p class="research-empty">No cached offers for this stat. History is still available.</p>':''}`}
 ${compact?'<details class="research-comparison-history"><summary>Recent games, minutes &amp; availability</summary>':''}
 ${`${chips(sampleOptions,'data-research-sample',sample,'History sample')}<section class="research-history"><div class="research-section-heading"><h3>${sampleOptions.find(x=>x[0]===sample)?.[1]||'Recent games'} · ${games.length} appearances</h3><span>${selection.target?hitText(games,selection.metric,selection.target):''}</span></div>${historyChart(games,selection.metric,selection.target)}<p class="research-muted">Completed appearances${['5','10','20'].includes(sample)?' across the two displayed seasons':''} · historical results, not tonight’s probability</p><div class="research-log"><table><caption>Game log · most recent first</caption><thead><tr><th>Date</th><th>Opponent</th><th>${esc(units[selection.metric])}</th><th>MIN</th></tr></thead><tbody>${games.map(g=>`<tr><td>${esc(g.date.slice(5))}</td><td>${esc(g.team)} ${g.venue==='home'?'vs':'@'} ${esc(g.opponent)}</td><td class="${selection.target&&g[selection.metric]>=selection.target?'research-hit-text':''}">${g[selection.metric]}${selection.target?g[selection.metric]>=selection.target?' ✓':' —':''}</td><td>${number(g.MIN,0)}</td></tr>`).join('')}</tbody></table></div></section>`}
 <div class="research-season-records"><div><span>${esc(data.season)}</span><strong>${hitText(profile.current,selection.metric,selection.target)}</strong></div><div><span>${esc(data.priorSeason)}</span><strong>${hitText(profile.previous,selection.metric,selection.target)}</strong></div></div>
 ${contextHTML(profile)}${compact?'</details>':''}
 ${row?`<details class="research-probabilities"><summary>Historical results, model estimate &amp; price</summary><p>Historical records above are observed frequencies. The current model estimates <strong>${number(row.productionEstimate?.estimatedHit)}%</strong> for this milestone. An unavailable estimate is shown as —.</p><p>Individual-price break-even: <strong>${Number.isFinite(row.decimal)&&row.decimal>1?number(100/row.decimal)+'%':'Unavailable'}</strong>. This is not a no-margin bookmaker probability or an exact parlay price.</p><p>Model calibration and same-game dependence remain limitations. No reliable edge is established by these numbers alone.</p></details>`:''}
 </article>`;
}
export function comparisonHTML(profiles,selections,data){
 if(profiles.length!==2)return '';
 const values=profiles.map((p,i)=>{const s=selections[i],r=selectedMarket(p,s),min=summary(p.current,'MIN',0);return [selectionLabel(s),r?formatAmerican(r.american):'No offer',hitText(p.current,s.metric,s.target),hitText(p.previous,s.metric,s.target),number(min.mean)+' min',availableAction(r,p,data.game)||'Fresh offer; review availability'];});
 const labels=['Selected milestone','Individual odds',data.season+' record',data.priorSeason+' record','Current-season minutes','Price / eligibility'];
 return `<h2>Compare before replacing</h2><div class="research-comparison-table"><table><thead><tr><th>Evidence</th>${profiles.map(p=>`<th>${esc(p.name)}</th>`).join('')}</tr></thead><tbody>${labels.map((label,i)=>`<tr><th>${esc(label)}</th>${values.map(v=>`<td>${esc(v[i])}</td>`).join('')}</tr>`).join('')}</tbody></table></div><p class="research-muted">Different stats retain their own thresholds and samples. A higher historical rate does not prove a better prediction tonight.</p>`;
}
