import {WINDOWS,targetsFor,HeatmapCache,marketURL,offered,comparison,intensity} from './milestone-heatmaps.mjs';
import {esc} from './sports-identity.mjs';
import {formatAmerican} from './points-math.mjs';
import {METRICS} from './player-explorer.mjs';
let jumped=false;
let storage=null;try{storage=sessionStorage;}catch{}
const cache=new HeatmapCache(storage),choices=new Map(),expanded=new Set();
const pct=v=>v==null?'—':v.toFixed(0)+'%';
export function mountHeatmaps(root,data,{metric='PTS',venue='all'}={}){
 for(const profile of data.profiles){
  const host=root.querySelector(`[data-player-id="${CSS.escape(String(profile.id))}"]`);if(!host)continue;
  const targets=targetsFor(profile,metric),rows=cache.get(profile,metric,targets,venue,data.cutoff),key=profile.id+':'+metric,window=choices.get(key)||'10';
  const hasModel=profile.markets.some(r=>r.metric===metric&&r.productionEstimate);
  const markets=new Map((profile.markets||[]).filter(r=>r.metric===metric).map(r=>[r.threshold,r]));
  const panel=document.createElement('details');panel.className='panel mh-panel';panel.id='milestone-heatmaps-'+profile.id;panel.open=new URLSearchParams(location.search).get('panel')==='heatmap'||expanded.has(profile.id);
  panel.innerHTML=`<summary>Milestone heatmap <span>${esc(profile.name)} · ${esc(METRICS[metric])}</span></summary><p><button type="button" data-mh-timing>Completion timing view ↗</button></p><p class="note">Observed appearances before ${esc(data.cutoff)}. Each window is a separate, overlapping sample; no windows are pooled.</p><div class="mh-controls"><label>History window<select data-mh-window aria-label="Historical comparison window for ${esc(profile.name)}">${WINDOWS.map(([w,label])=>`<option value="${w}" ${w===window?'selected':''}>${label}</option>`).join('')}</select></label><label class="mh-all"><input type="checkbox" data-mh-all> Show all windows on mobile</label></div><div class="mh-scroll" tabindex="0" aria-label="Milestone frequency table for ${esc(profile.name)}"><table class="mh-grid"><caption class="sr-only">${esc(profile.name)} ${esc(METRICS[metric])}. Historical hit counts and percentages, distinct from the existing Bayesian estimate.</caption><thead><tr><th scope="col">X+</th>${WINDOWS.map(([w,label])=>`<th scope="col" data-mh-col="${w}" ${w===window?'class="mh-selected"':''}>${esc(w==='current'?data.season:w==='previous'?data.priorSeason:label)}</th>`).join('')}<th scope="col">${hasModel?'Book / model':'Sportsbook'}</th></tr></thead><tbody>${rows.map(r=>{
   const m=markets.get(r.target),live=offered(m,data.game),c=comparison(r.cells[window],m),url=live?marketURL(m):'';
   return `<tr><th scope="row">${r.target}+${live?'<small class="mh-offered" title="Observed current sportsbook offer">Offered</small>':''}</th>${WINDOWS.map(([w,label])=>{const x=r.cells[w];return `<td data-mh-col="${w}" class="${intensity(x.percent)} ${w===window?'mh-selected':''}" aria-label="${esc(profile.name+' '+r.target+'+ '+METRICS[metric]+', '+label+': '+(x.n?x.hits+' of '+x.n+', '+pct(x.percent):'No eligible appearances'))}"><b>${pct(x.percent)}</b><small>${x.n?x.hits+'/'+x.n:'n=0'}</small></td>`;}).join('')}<td class="mh-market">${url?`<a href="${esc(url)}" aria-label="Open ${esc(profile.name)} ${r.target}+ ${esc(METRICS[metric])} market">${esc(formatAmerican(m.american))} ↗</a>`:m?`<span>${m.priceState==='unavailable'?'Withdrawn':m.american==null?'Odds unavailable':esc(formatAmerican(m.american))}</span><small>Saved / unconfirmed offer</small>`:'<small>Research threshold<br>No observed offer</small>'}${c?`<span class="mh-model">Bayesian ${pct(c.bayesian)}</span><small>Observed − model ${c.difference==null?'—':(c.difference>0?'+':'')+c.difference.toFixed(1)+' pp'}</small>`:''}</td></tr>`;
  }).join('')}</tbody></table></div><div class="mh-legend" aria-label="Observed hit frequency scale"><span class="v0">0–29%</span><span class="v30">30–49%</span><span class="v50">50–69%</span><span class="v70">70–89%</span><span class="v90">90–100%</span></div><p class="pe-technical">Percentages are historical frequencies, not a new probability forecast. Model values are existing cached pregame estimates. Differences are percentage points, not an estimated betting edge. Research thresholds do not imply an available sportsbook offer. Odds links open the current board for review and never add a leg.</p><p class="pe-technical">${profile.historySources.map(s=>esc(s.season)+': '+esc(s.fetchedAt||'Unavailable')+(s.stale?' · saved / stale':'')).join('<br>')}</p>`;
  host.querySelector('.mh-panel')?.remove();host.querySelector('section')?.after(panel);
  if(!jumped&&new URLSearchParams(location.search).get('panel')==='heatmap'){jumped=true;requestAnimationFrame(()=>panel.scrollIntoView({block:'start',behavior:'auto'}));}
  panel.querySelector('[data-mh-timing]').addEventListener('click',()=>{const t=host.querySelector('.ttm-panel');if(t){t.open=true;t.scrollIntoView({block:'start',behavior:'auto'});}});
  panel.addEventListener('toggle',()=>{if(panel.open)expanded.add(profile.id);else expanded.delete(profile.id);});
  panel.querySelector('[data-mh-window]').addEventListener('change',e=>{choices.set(key,e.target.value);expanded.add(profile.id);mountHeatmaps(root,data,{metric,venue});});
  panel.querySelector('[data-mh-all]').addEventListener('change',e=>panel.classList.toggle('mh-show-all',e.target.checked));
 }
}
