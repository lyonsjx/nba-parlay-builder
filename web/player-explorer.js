import {stateView} from './ux-states.mjs';
import {readContext,resolveContext,rememberContext} from './workspace-context.mjs';
import {minutesDistribution,probabilityComparison,percentProbability} from './ux-analytics.mjs';
import {mountPlayerView} from './md-player-view.mjs';
import {requestJSON} from './workflow-client.mjs';
import {mountTiming} from './milestone-timing.js';
import {mountHeatmaps} from './milestone-heatmaps.js';
import {METRICS,selectWindow,summary,splits,returnURL,displayPriceState} from './player-explorer.mjs';
import {esc,playerAvatar,teamBadge,matchupIdentity,setIdentityHTML} from './sports-identity.mjs';
import {formatAmerican} from './points-math.mjs';
const $=id=>document.getElementById(id),query=new URLSearchParams(location.search);const restoredContext=resolveContext(location.search,readContext().value);for(const k of ['game','book','player'])if(!query.has(k)&&restoredContext[k])query.set(k,restoredContext[k]);
let ids=[query.get('player')||'',query.get('compare')||''].filter(Boolean),game=query.get('game')||'',book=query.get('book')==='bet365'?'bet365':'fanduel',metric=METRICS[query.get('metric')]?query.get('metric'):METRICS[restoredContext.prop]?restoredContext.prop:'PTS',data=null,generation=0,controller=null;
const warmed=new Set(),fmt=(n,d=1)=>Number.isFinite(n)?n.toFixed(d):'—',pct=n=>Number.isFinite(n)?fmt(n)+'%':'—';
function notifyReady(status){if(window.parent!==window&&query.get('embedded')==='1')window.parent.postMessage({type:'courtside-research-ready',status},location.origin);}
$('pe-book').value=book;for(const [id,key]of [['pe-window','sample'],['pe-venue','venue']])if(restoredContext[key])$(id).value=restoredContext[key];
$('pe-tabs').innerHTML=Object.entries(METRICS).map(([k,v])=>`<button type="button" data-metric="${k}" aria-pressed="${k===metric}">${v}</button>`).join('');
$('pe-target').value=metric==='PTS'?20:metric==='REB'?6:metric==='AST'?4:2;
function target(){return Math.max(1,Math.min(150,Math.round(Number($('pe-target').value)||1)));}
function syncURL(){rememberContext({game,book,player:ids[0],sample:$('pe-window').value,venue:$('pe-venue').value});const p=new URLSearchParams(location.search);p.set('player',ids[0]||'');if(ids[1])p.set('compare',ids[1]);else p.delete('compare');p.set('game',game);p.set('book',book);p.set('metric',metric);history.replaceState(null,'','?'+p);const back=new URL(returnURL(query.get('return')||'/?'+new URLSearchParams({game,book,view:'builder',prop:metric})),location.origin);back.searchParams.set('book',book);back.searchParams.set('prop',metric);$('pe-return').href=back.pathname+back.search+back.hash;}
function chart(games,key,threshold,pid){
 if(!games.length)return '<p class="note">No verified earlier appearances in this sample.</p>';
 const gs=[...games].reverse(),w=360,h=140,left=25,bottom=116,max=Math.max(1,...gs.map(g=>g[key]),threshold||0)*1.12,scale=v=>bottom-v/max*96,step=330/gs.length;
 return `<label class="pe-game-picker">Inspect a game<select data-pe-game-picker="${esc(pid)}"><option value="">Choose an appearance</option>${games.map(g=>`<option value="${esc(g.id)}">${esc(g.date+' · '+g[key]+' '+key+' · vs '+g.opponent)}</option>`).join('')}</select></label><svg class="pe-chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(key)} by completed appearance"><title>${esc(key)} history · ${gs.length} unique appearances</title><text x="0" y="18">${fmt(max,0)}</text><text x="12" y="117">0</text>${threshold?`<line x1="25" x2="355" y1="${scale(threshold)}" y2="${scale(threshold)}" stroke="var(--md-sys-color-primary)" stroke-dasharray="4 3"/><text x="355" y="${Math.max(12,scale(threshold)-4)}" text-anchor="end">${threshold}+</text>`:''}${gs.map((g,i)=>`<g role="button" tabindex="0" data-pe-game="${esc(pid+':'+g.id)}" aria-label="${esc(g.date+' vs '+g.opponent+': '+g[key]+' '+key+', '+g.MIN+' minutes')}"><rect x="${left+i*step+1}" y="${scale(g[key])}" width="${Math.max(1,step-2)}" height="${Math.max(1,bottom-scale(g[key]))}" rx="1" fill="${threshold&&g[key]>=threshold?'var(--md-sys-color-primary)':'var(--md-sys-color-outline)' }"><title>${esc(g.date+' · '+g.team+' '+g.venue+' vs '+g.opponent+' · '+g[key]+' '+key+' · '+fmt(g.MIN)+' MIN')}</title></rect></g>`).join('')}<text x="25" y="134">${gs[0].date.slice(5)}</text><text x="355" y="134" text-anchor="end">${gs.at(-1).date.slice(5)}</text></svg>`;
}
function statBox(s,label){return `<div class="pe-summary"><div><span>${esc(label)} mean</span><b>${fmt(s.mean)}</b></div><div><span>Median</span><b>${fmt(s.median)}</b></div><div><span>Sample SD</span><b>${fmt(s.sd)}</b></div><div class="is-hit"><span>${target()}+ hit rate</span><b>${pct(s.hitRate)}</b></div></div>`;}
function comparisonHTML(){
 if(data.profiles.length!==2)return '';
 const stats=data.profiles.map(p=>summary(selectWindow(p,$('pe-window').value,$('pe-venue').value),metric,target()));
 const rows=[['Mean · '+METRICS[metric],v=>fmt(v.mean)],['Median',v=>fmt(v.median)],['Reached '+target()+'+',v=>pct(v.hitRate)],['Hits / appearances',v=>v.n?v.hits+' / '+v.n:'—']];
 const windowLabel=$('pe-window').selectedOptions[0].textContent,venueLabel=$('pe-venue').selectedOptions[0].textContent;
 return `<section class="pe-comparison panel" aria-labelledby="pe-comparison-title"><h2 id="pe-comparison-title">Side by side</h2><p class="note">${esc(windowLabel)} · ${esc(venueLabel)} · Completed appearances, not forecasts</p><table><thead><tr><th scope="col">${esc(METRICS[metric])}</th>${data.profiles.map(p=>`<th scope="col">${esc(p.name)}</th>`).join('')}</tr></thead><tbody>${rows.map(([label,value])=>`<tr><th scope="row">${esc(label)}</th>${stats.map(v=>`<td>${esc(value(v))}</td>`).join('')}</tr>`).join('')}</tbody></table><p class="note">Player details and full-size charts below. Each sample is counted separately.</p></section>`;
}
function playerHTML(p){
 const gs=selectWindow(p,$('pe-window').value,$('pe-venue').value),s=summary(gs,metric,target()),season=summary(p.current,metric,target()),split=splits(p,metric,target()),role=p.role||{},minutes=summary(gs,'MIN',0);
 const currentMeans=Object.keys(METRICS).map(m=>`<span>${esc(METRICS[m])}<b>${fmt(summary(p.current,m,0).mean)}</b></span>`).join('');
 const markets=p.markets.filter(r=>r.metric===metric),op=p.opponentContext;
 const roleLabel=p.pregame?.rotation?.label||(role.sample<5?'Insufficient history':role.roleIndicators?.roleChanged?'Playing time / team flag':role.last10Mean&&role.last10SD/role.last10Mean>=.25?'Variable recent minutes':'Stable recent minutes');
 return `<article class="pe-profile" data-player-id="${esc(p.id)}"><section class="panel" data-research-group="identity"><div class="pe-player-heading">${playerAvatar(p,{size:40,priority:true})}<div><h2>${esc(p.name)}</h2><small>${p.team?teamBadge(p.team,{size:18}):'Current team unverified'} · ${esc(data.season)}</small></div></div><div class="pe-season-averages">${currentMeans}</div><p class="note">Current season · ${p.current.length} earlier appearances · ${p.previous.length} in ${esc(data.priorSeason)}</p>${p.historyWarnings.map(w=>`<p class="pe-warning">${esc(w)}</p>`).join('')}<details><summary>NBA source times</summary>${p.historySources.map(s=>`<p class="pe-technical">${esc(s.season)} · ${s.available?'NBA history':'Unavailable'} · ${esc(s.fetchedAt||'No timestamp')}${s.stale?' · saved / stale':''}</p>`).join('')}</details></section><section class="panel" data-research-group="overview"><h3>${esc(METRICS[metric])} · ${gs.length} appearances</h3>${statBox(s,METRICS[metric])}<p class="note">${s.hits}/${s.n} reached ${target()}+ · Average minutes ${fmt(minutes.mean)}${s.n<10?' · Small sample':''}</p>${chart(gs,metric,target(),p.id)}<div class="pe-legend"><span>Reached X+</span><span>Below X+</span></div><p class="note" data-chart-detail="${esc(p.id)}">Tap a bar for the game and minutes.</p></section><section class="panel" data-research-group="overview"><h3>Minutes &amp; role</h3><span class="pe-badge">${esc(roleLabel)}</span><p class="note">Last 5: ${fmt(role.last5Mean)} min · Last 10: ${fmt(role.last10Mean)} min · Minutes SD: ${fmt(role.last10SD)}<br>Descriptive 10th–90th percentile: ${fmt(role.p10)}–${fmt(role.p90)} min</p>${minutesDistribution(gs.map(g=>g.MIN),{role:roleLabel})}${(role.warnings||[]).map(w=>`<p class="note">${esc(w)}</p>`).join('')}${p.pregame?`<p class="note">Availability: ${esc(p.pregame.availability?.status||'Unknown')} · checked ${esc(p.pregame.assessedAt||'unknown')}<br>Statistical role flags are separate from confirmed coaching or injury information.</p>`:''}<p class="pe-technical">Minutes history is not a pregame minutes projection. Experimental minutes adjustments remain inactive.</p></section><section class="panel" data-research-group="splits"><h3>Venue &amp; head-to-head</h3><div class="pe-scroll"><table><thead><tr><th>Two-season split</th><th>n</th><th>Mean</th><th>${target()}+ hits</th></tr></thead><tbody>${[['Home',split.home],['Away',split.away],[p.opponent?'vs '+p.opponent:'Opponent unknown',split.h2h]].map(([name,x])=>`<tr><td>${esc(name)}</td><td>${x.n}</td><td>${fmt(x.mean)}</td><td>${x.hits}/${x.n}<small>${pct(x.hitRate)}</small></td></tr>`).join('')}</tbody></table></div><p class="${split.h2h.n<10?'pe-warning':'note'}">${split.h2h.n<10?'Small head-to-head sample. ':''}Head-to-head history is descriptive and does not prove an edge.</p></section><section class="panel" data-research-group="matchup"><h3>Opponent context ${p.opponent?'· '+esc(p.opponent):''}</h3>${op?.last20?.n?`<p class="note">${esc(op.season)} · last ${op.last20.n} complete team games · through ${esc(op.last20.through)}${!op.currentSeasonAvailable?'<br>Current-season opponent metrics are unavailable; this is previous-season context.':''}</p><div class="pe-opponent-grid">${[['Pace proxy','pace'],['Defensive rating proxy','defRating'],['Points allowed / 48','pointsAllowed'],['Rebounds allowed / 48','reboundsAllowed'],['Assists allowed / 48','assistsAllowed'],['3PA allowed / 48','threesAttemptedAllowed'],['3PM allowed / 48','threesMadeAllowed']].map(([label,k])=>`<span>${label}<b>${fmt(op.last20.values[k])}</b></span>`).join('')}</div><details><summary>Definitions &amp; full season</summary><p class="pe-technical">${esc(op.definition)} Full-season support: ${op.seasonSummary.n} team games.</p><table>${Object.entries(op.seasonSummary.values).map(([k,v])=>`<tr><td>${esc(k)}</td><td>${fmt(v)}</td></tr>`).join('')}</table></details>`:'<p class="note">Verified opponent context is unavailable.</p>'}<p class="pe-technical">No matchup probability adjustment is applied.</p></section><section class="panel pe-markets" data-research-group="props"><h3>${esc(book==='fanduel'?'FanDuel':'bet365')} · observed ${esc(METRICS[metric])} milestones</h3>${markets.length?`<div class="pe-scroll"><table><thead><tr><th>X+</th><th>Individual odds</th><th>Bayesian hit</th><th>Window hits</th></tr></thead><tbody>${markets.map(r=>{const h=summary(gs,metric,r.threshold),rec=r.productionEstimate,state=displayPriceState(r,data.game);return `<tr><td><button class="pe-market-target" type="button" data-target="${r.threshold}" aria-label="Research ${r.threshold}+ ${metric}">${r.threshold}+</button></td><td><span class="pe-market-odds">${Number.isFinite(r.american)&&state!=='invalid'?esc(formatAmerican(r.american)):'—'}</span><small class="pe-badge ${esc(state)}">${esc(state)}</small></td><td>${rec?pct(rec.estimatedHit):'Unavailable'}${rec?`<small>${esc(rec.evidence||'Unrated')} evidence</small><small>90%: ${fmt(rec.lower)}–${fmt(rec.upper)}%</small>`:''}</td><td>${h.hits}/${h.n}<small>${pct(h.hitRate)}</small></td></tr>`;}).join('')}</tbody></table></div><details><summary>Price and estimate timestamps</summary>${markets.map(r=>`<p class="pe-technical">${r.threshold}+ · ${esc(displayPriceState(r,data.game))} · ${esc(r.priceAt||'unknown time')}<br>${esc(r.estimateNote)}</p>${probabilityComparison({decimal:r.decimal,probability:percentProbability(r.productionEstimate?.estimatedHit),lower:percentProbability(r.productionEstimate?.lower),upper:percentProbability(r.productionEstimate?.upper)})}<p class="pe-technical">${r.productionEstimate?.flags?.length?'<br>'+r.productionEstimate.flags.map(esc).join(' · '):''}</p>`).join('')}</details>`:'<p class="note">No cached offers for this player/stat and exact game/book. No odds or probabilities were invented. The normal Builder collector supplies market observations.</p>'}<p class="pe-technical">Individual observed prices; an SGP sportsbook quote can differ.</p></section><details class="panel" data-research-group="splits"><summary>Game-by-game · ${gs.length} appearances</summary><div class="pe-game-table"><table><thead><tr><th>Date / team</th><th>Matchup</th><th>${esc(metric)}</th><th>MIN</th><th>X+</th></tr></thead><tbody>${gs.map(g=>`<tr><td>${esc(g.date)}<small>${esc(g.team)}</small></td><td>${g.venue==='home'?'vs':'@'} ${esc(g.opponent)}</td><td>${g[metric]}</td><td>${fmt(g.MIN)}</td><td>${g[metric]>=target()?'Hit':'Below'}</td></tr>`).join('')}</tbody></table></div></details></article>`;
}
const searchFeedback=document.createElement('p');searchFeedback.id='pe-search-status';searchFeedback.className='note';searchFeedback.setAttribute('role','status');searchFeedback.setAttribute('aria-live','polite');searchFeedback.hidden=true;$('pe-search').closest('label').after(searchFeedback);
function syncPlayers(){
 if(!data)return;
 const search=$('pe-search').value.trim().toLowerCase();
 const all=[...new Map([...(search||!data.options.length?data.directory||[]:[]),...data.options,...data.profiles].map(p=>[String(p.id),p])).values()];
 const count=search?all.filter(p=>p.name.toLowerCase().includes(search)).length:0;
 searchFeedback.hidden=!search;searchFeedback.textContent=!search?'':count?`${count} matching ${count===1?'player':'players'}. Your selected players remain available.`:`No players match “${$('pe-search').value.trim()}”. Your selected players are kept; clear the search to browse again.`;
 const matches=all.filter(p=>ids.includes(String(p.id))||!search||p.name.toLowerCase().includes(search)).sort((a,b)=>a.name.localeCompare(b.name));
 $('pe-player').replaceChildren(...matches.map(p=>new Option(p.name+(p.team?' · '+p.team:''),p.id)));$('pe-player').value=ids[0];
 $('pe-compare').replaceChildren(new Option('No comparison',''),...matches.filter(p=>String(p.id)!==ids[0]).map(p=>new Option(p.name+(p.team?' · '+p.team:''),p.id)));$('pe-compare').value=ids[1]||'';
}
function render(){
 if(!data)return;
 $('pe-tabs').querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.metric===metric)));
 const expanded=new Map([...$('pe-profiles').querySelectorAll('.pe-profile')].map(p=>[p.dataset.playerId,[...p.querySelectorAll('details:not(.mh-panel):not(.ttm-panel)')].map(d=>d.open)]));
 $('pe-profiles').classList.toggle('is-single',data.profiles.length===1);setIdentityHTML($('pe-profiles'),comparisonHTML()+data.profiles.map(playerHTML).join(''));
 for(const p of $('pe-profiles').querySelectorAll('.pe-profile'))[...p.querySelectorAll('details:not(.mh-panel):not(.ttm-panel)')].forEach((d,i)=>{if(expanded.has(p.dataset.playerId))d.open=!!expanded.get(p.dataset.playerId)[i];});
 $('pe-definition').textContent=`Before ${data.cutoff} · ${data.season} / ${data.priorSeason} · Each window counts unique appearances independently. No overlapping-window pooling.${data.game&&data.cutoff<new Date().toLocaleDateString('en-CA',{timeZone:'America/Toronto'})?' Historical game: current roster labels and later source retrievals are not archived pregame information.':''}`;
 $('pe-matchup').innerHTML=(data.game?matchupIdentity(data.game,{size:24}):'')+`<p class="note">${esc(book==='fanduel'?'FanDuel':'bet365')} · research only</p>`;
 const a=data.research['contextual-milestones'],m=data.research['expected-minutes'];$('pe-research-content').innerHTML=`<p><b>Matchup-adjusted study</b> · ${esc(a.period||'Unavailable')}</p><table><tr><th>Category</th><th>Retrospective evidence</th><th>Milestones</th></tr>${Object.entries(a.categories||{}).map(([k,v])=>`<tr><td>${esc(METRICS[k]||k)}</td><td>${esc(v.label||'Unknown')}</td><td>${v.n??'—'}</td></tr>`).join('')}</table><p><b>Expected-minutes study</b> · ${esc(m.period||'Unavailable')}<br>Selected historical baseline: ${esc(m.minutes?.selected||'Unavailable')}. MAE ${fmt(m.minutes?.error?.mae,2)} min; RMSE ${fmt(m.minutes?.error?.rmse,2)} min.<br>${esc(m.minutes?.participationWarning||'')}</p><p class="pe-warning">${esc(data.historicalWarning||'These are retrospective research results, not prospective proof.')}</p><a href="/model-health.html#individual">Inspect Model Health →</a>`;
 mountHeatmaps($('pe-profiles'),data,{metric,venue:$('pe-venue').value});
 mountTiming($('pe-profiles'),data,{metric});
 mountPlayerView($('pe-profiles'));
 syncURL();
}
async function fetchJSON(url,signal){return requestJSON(url,{signal,timeoutMs:15000});}
let loading=false;
async function load(warm=true){
 loading=true;
 const turn=++generation;controller?.abort();const active=new AbortController();controller=active;const signal=active.signal;
 const requestTimer=setTimeout(()=>active.abort(),20000);$('pe-status').textContent='Reading the selected player, game and sportsbook…';$('pe-profiles').innerHTML=stateView({kind:'loading',title:'Reading player research',reason:'Checking cached NBA history and exact-game market observations. This request has a bounded timeout.'});
 try{
  const next=await fetchJSON('/api/player-explorer?'+new URLSearchParams({players:ids.join(','),game,book}),signal);if(turn!==generation)return;
  data=next;syncPlayers();
  render();notifyReady('ready');$('pe-status').textContent=data.gameWarning||'Saved NBA sources and exact-game market observations. Production probabilities are unchanged.';clearTimeout(requestTimer);
  const missing=warm?data.profiles.flatMap(p=>p.historySources.filter(s=>!s.available).map(s=>({player:p.id,season:s.season}))).filter(x=>!warmed.has(x.player+':'+x.season)):[];
  for(const x of missing){if(turn!==generation||signal.aborted)return;warmed.add(x.player+':'+x.season);$('pe-status').textContent=`Loading missing ${x.season} NBA history through the existing cache…`;const warmTimer=setTimeout(()=>active.abort(),25000);try{await fetchJSON('/api/analyze?'+new URLSearchParams({...x,metric:'PTS',window:'0',type:'Regular Season'}),signal);}catch(e){if(e.name==='AbortError'){if(turn===generation)$('pe-status').textContent='Missing NBA history could not finish loading; verified cached details remain visible.';return;}}finally{clearTimeout(warmTimer);}}
  if(missing.length&&turn===generation)await load(false);
 }catch(e){if(turn!==generation)return;notifyReady('failed');$('pe-status').textContent=e.name==='AbortError'?'Player research timed out; saved data remains available in Builder.':e.message;$('pe-profiles').innerHTML=stateView({kind:'failed',title:'Player inputs could not be verified',reason:'No data or odds were filled in. Retry this player or choose another verified NBA identity above.',actions:[{action:'retry-player',label:'Retry player research'}],detail:e.message});}
 finally{clearTimeout(requestTimer);if(turn===generation)loading=false;}
}
$('pe-tabs').addEventListener('click',e=>{const k=e.target.closest('[data-metric]')?.dataset.metric;if(!k)return;metric=k;$('pe-target').value=k==='PTS'?20:k==='REB'?6:k==='AST'?4:2;render();});
for(const id of ['pe-window','pe-venue'])$(id).addEventListener('change',render);
$('pe-target').addEventListener('change',()=>{$('pe-target').value=target();render();});
$('pe-player').addEventListener('change',()=>{ids=[$('pe-player').value,...ids.slice(1).filter(p=>p!==$('pe-player').value)];load();});
$('pe-compare').addEventListener('change',()=>{ids=[ids[0],$('pe-compare').value].filter(Boolean);load();});
let directory=null,directoryRequest=null;
$('pe-search').addEventListener('input',async()=>{
 if(data){syncPlayers();return;}
 if(!$('pe-search').value.trim())return;
 try{directoryRequest||=fetchJSON('/api/players');directory||=await directoryRequest;
 const term=$('pe-search').value.trim().toLowerCase(),rows=(directory.players||[]).filter(p=>(p.full_name||p.name||'').toLowerCase().includes(term)).slice(0,20);
 $('pe-player').replaceChildren(new Option('Choose a player',''),...rows.map(p=>new Option(p.full_name||p.name,String(p.id))));
 $('pe-status').textContent=rows.length?'Choose a matching NBA player to open verified research.':'No matching player in the saved NBA directory.';
 }catch{$('pe-status').textContent='The player directory is unavailable. Open a player from Tonight.';directoryRequest=null;}
});
$('pe-heatmaps-open').addEventListener('click',e=>{e.preventDefault();document.querySelectorAll('.mh-panel').forEach(p=>p.open=true);document.querySelector('.mh-panel')?.scrollIntoView({block:'start',behavior:'auto'});});
$('pe-book').addEventListener('change',()=>{book=$('pe-book').value;load(false);});
$('pe-profiles').addEventListener('click',e=>{const n=e.target.closest('[data-target]');if(n){$('pe-target').value=n.dataset.target;render();return;}const g=e.target.closest('[data-pe-game]');if(g){const [pid,gid]=g.dataset.peGame.split(':'),p=data.profiles.find(p=>p.id===pid),row=[...p.current,...p.previous].find(r=>r.id===gid);if(row)document.querySelector(`[data-chart-detail="${CSS.escape(pid)}"]`).textContent=`${row.date} · ${row.team} ${row.venue==='home'?'vs':'@'} ${row.opponent} · ${row[metric]} ${metric} · ${fmt(row.MIN)} MIN`;}});
$('pe-profiles').addEventListener('change',e=>{const picker=e.target.closest('[data-pe-game-picker]');if(!picker||!picker.value)return;const key=picker.dataset.peGamePicker+':'+picker.value;document.querySelector(`[data-pe-game="${CSS.escape(key)}"]`)?.dispatchEvent(new MouseEvent('click',{bubbles:true}));});
$('pe-profiles').addEventListener('keydown',e=>{if(['Enter',' '].includes(e.key)&&e.target.closest('[data-pe-game]')){e.preventDefault();e.target.closest('[data-pe-game]').dispatchEvent(new MouseEvent('click',{bubbles:true}));}});
document.addEventListener('click',e=>{if(e.target.closest('[data-ux-action=retry-player]'))load(false);});
if(!ids.length){$('pe-profiles').innerHTML=stateView({kind:'empty',title:'Choose a player to start',reason:'Search the NBA directory above, or open a verified player from Tonight. No default player was invented.'});$('pe-status').textContent='Open the explorer from a player in Builder, Suggested Legs, Parlay Lab, Advisor or the bet log.';}else load();

async function refreshCached(){
 if(document.hidden||loading||!data)return;
 const turn=generation,control=new AbortController(),timeout=setTimeout(()=>control.abort(),10000);
 try{const next=await fetchJSON('/api/player-explorer?'+new URLSearchParams({players:ids.join(','),game,book}),control.signal);if(turn===generation){data=next;render();$('pe-status').textContent=data.gameWarning||'Saved research updated automatically. Original production probabilities are unchanged.';}}
 catch{if(turn===generation)$('pe-status').textContent='Cached research refresh is delayed. Source timestamps and saved-price labels remain visible.';}
 finally{clearTimeout(timeout);}
}
setInterval(()=>{if(!document.hidden){if(data)render();refreshCached();}},60000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden){if(data)render();refreshCached();}});

if(window.parent!==window&&query.get('embedded')==='1'){
 document.body.classList.add('pe-embedded');
 document.addEventListener('keydown',event=>{if(event.key==='Escape'&&!document.querySelector('dialog[open]')){event.preventDefault();window.parent.postMessage({type:'courtside-research-close'},location.origin);}});
 document.addEventListener('click',event=>{
  const a=event.target.closest('a[href]');if(!a||event.metaKey||event.ctrlKey||event.shiftKey)return;const u=new URL(a.href,location.href);
  if(u.origin===location.origin&&u.pathname==='/'&&u.searchParams.get('marketContract')){event.preventDefault();window.parent.postMessage({type:'courtside-research-market',url:u.pathname+u.search+u.hash},location.origin);}
 });
}
