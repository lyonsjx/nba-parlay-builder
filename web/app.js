import {nextMatchup} from './market-session.mjs';
import {readContext,resolveContext,rememberContext,contextValidity} from './workspace-context.mjs';
import {setupSlateBoost} from './slate-boost.js';
import {setupMobileShell} from './mobile-shell.js';
import {setupPoints,syncPoints} from './points.js';
import {playerAvatar,teamLogo,teamBadge,matchupIdentity,setIdentityHTML} from './sports-identity.mjs';
import {torontoDate,scheduleRefreshDue} from './slate-state.mjs';
const $ = id => document.getElementById(id);
const METRICS = [
  ['PTS','Points','◎'],['REB','Rebounds','↗'],['AST','Assists','⇄'],['FG3M','Threes made','③'],
  ['PRA','Pts + reb + ast','⌘'],['PR','Pts + rebounds','＋'],['PA','Pts + assists','＋'],['RA','Reb + assists','＋'],
  ['STL','Steals','◇'],['BLK','Blocks','⊞'],['TOV','Turnovers','↶'],['MIN','Minutes','◷']
];
const INITIAL = {player:'1630567',season:'2025-26',type:'Regular Season',metric:'PTS',window:'10',venue:'all',opponent:'',line:'',game:'',prop:'PTS',book:'fanduel',view:'builder'};
let state = {...INITIAL};
let directory=[], teamList=[], report=null, requestController=null, requestVersion=0, lineTimer=null, toastTimer=null, watchlist=[];
let directoryReady=false,directoryPromise=null,directoryError='';
let slate=null, selectedRoster=null, rosterController=null, rosterVersion=0;
let slateLoading=false,slateAttempt=0,slateFailed=false;
let renderedSlateGame='',explicitGame='';
let scheduleBets=new Map();
let builderScroll=0,researchReturnFocus=null;
let reportStateKey='';
const escape = value => String(value ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fixed = (value,digits=1) => value == null ? '—' : Number(value).toFixed(digits);
const metricName = () => METRICS.find(m=>m[0]===state.metric)?.[1] || 'Points';
const shortMetric = () => ({FG3M:'3PM',PRA:'PRA',PR:'PR',PA:'PA',RA:'RA'}[state.metric] || state.metric);
const dateLabel = date => new Date(date+'T12:00:00Z').toLocaleDateString('en-CA',{month:'short',day:'numeric',timeZone:'America/Toronto'});
const player = () => directory.find(p=>String(p.id)===state.player)||(String(report?.player?.id)===state.player?report.player:null);
function notify(message) { $('toast').textContent=message; $('toast').classList.add('visible'); clearTimeout(toastTimer); toastTimer=setTimeout(()=>$('toast').classList.remove('visible'),2700); }
function setStatus(message,error=false) { $('status').textContent=message; $('status').classList.toggle('error',error); }
function configKey(config) { return JSON.stringify(Object.fromEntries(Object.keys(INITIAL).filter(k=>k!=='view').map(k=>[k,String(config[k]??'')]))); }
function syncURL(preferCache=false) { rememberContext(state);document.dispatchEvent(new CustomEvent('courtside:context'));const params=new URLSearchParams(state);const tab=document.body.dataset.mdPanel;if(tab)params.set('tab',tab); history.replaceState(history.state,'','?'+params.toString()+location.hash); syncPoints({preferCache}); }
function renderView(){
  const research=state.view==='research';
  document.dispatchEvent(new CustomEvent('courtside:viewchange'));
  $('builder-view').hidden=research;$('research-view').hidden=!research;
  for(const [id,active] of [['builder-open',!research],['research-open',research]]){
    $(id).classList.toggle('nav-active',active);
    if(active)$(id).setAttribute('aria-current','page');else $(id).removeAttribute('aria-current');
  }
  if(research&&report)renderChart(report.games,report.summary,state.line!==''&&Number.isFinite(Number(state.line)));
}
function switchView(view,push=true){
  if(state.view===view){renderView();return;}
  if(state.view==='builder'){builderScroll=window.scrollY;researchReturnFocus=document.activeElement;}
  if(push)history.pushState(history.state,'',location.href);
  state.view=view;renderView();syncURL();
  if(view==='research'){
    window.scrollTo({top:0,behavior:'instant'});
    $('research-title').focus({preventScroll:true});
  }else{
    window.scrollTo({top:builderScroll,behavior:'instant'});
    (researchReturnFocus?.isConnected?researchReturnFocus:$('builder-open')).focus({preventScroll:true});
  }
}
function openResearch(id,metric){
  void loadDirectory();
  if(id){
    const changed=state.player!==id||state.metric!==(metric||state.prop);
    state.player=id;state.metric=metric||state.prop;state.line='';state.venue='all';state.opponent='';
    if(changed){report=null;renderReport();}
  }
  switchView('research');
  void update();
}
function matchupContext() {
  if(!selectedRoster || selectedRoster.game.id!==state.game)return null;
  const side=selectedRoster.teams.find(side=>side.players.some(member=>member.id===state.player));
  if(!side)return null;
  const opponent=selectedRoster.game[side.side==='home'?'away':'home'];
  return {game:selectedRoster.game,side:side.side,team:side.team,opponent};
}
function renderMatchupContext() {
  const context=matchupContext();
  $('matchup-context').hidden=!context;
  if(context)$('matchup-context-text').textContent=`Tonight: ${context.game.away.abbreviation} @ ${context.game.home.abbreviation} · ${context.team.abbreviation} ${context.side==='home'?'home':'away'} vs ${context.opponent.abbreviation}`;
  $('roster-teams').querySelectorAll('[data-roster-player]').forEach(button=>{const selected=button.dataset.rosterPlayer===state.player;button.classList.toggle('selected',selected);button.setAttribute('aria-pressed',String(selected));});
}
function gameTime(game) {
  if(game.status!==1)return game.statusText||'Status unavailable';
  if(!game.startsAt)return game.statusText||'Time TBD';
  return new Date(game.startsAt).toLocaleTimeString('en-CA',{hour:'numeric',minute:'2-digit',timeZone:'America/Toronto'})+' ET';
}
function updateScheduleNavigation(){
  const rail=$('tonight-games'),selected=rail.querySelector('.selected');
  if(rail.clientWidth&&renderedSlateGame!==state.game){
    if(selected)rail.scrollLeft=selected.offsetLeft-(rail.clientWidth-selected.offsetWidth)/2;
    renderedSlateGame=state.game;
  }
  const overflow=rail.scrollWidth>$('schedule-rail').clientWidth+2;
  $('slate-prev').hidden=!overflow;$('slate-next').hidden=!overflow;
  $('slate-prev').disabled=rail.scrollLeft<=4;
  $('slate-next').disabled=rail.scrollLeft+rail.clientWidth>=rail.scrollWidth-4;
}
function scrollSchedule(direction){
  const rail=$('tonight-games');
  rail.scrollBy({left:direction*Math.max(164,rail.clientWidth*.8),behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
}
function gameLabel(game){return game.away.name+' at '+game.home.name+', '+gameTime(game);}
function updateScheduleBets(bets){
  scheduleBets=new Map();
  for(const bet of bets){
    const book=bet.book||bet.legs?.[0]?.book;
    if(bet.archived||!['fanduel','bet365'].includes(book))continue;
    // A same-game parlay counts once for the game, regardless of leg count.
    for(const gameId of new Set((bet.legs||[]).map(leg=>leg.gameId).filter(Boolean))){
      const counts=scheduleBets.get(gameId)||{};
      counts[book]=(counts[book]||0)+1;scheduleBets.set(gameId,counts);
    }
  }
  renderScheduleBets();
}
function renderScheduleBets(){
  for(const game of slate?.games||[]){
    const button=$('tonight-games').querySelector(`[data-game="${CSS.escape(game.id)}"]`);
    if(!button)continue;
    const counts=scheduleBets.get(game.id)||{},badges=button.querySelector('.game-bets');
    const books=[['fanduel','FanDuel'],['bet365','bet365']].filter(([book])=>counts[book]);
    badges.hidden=!books.length;
    badges.innerHTML=books.map(([book,name])=>`<span class="game-bet-tag ${book}" data-bet-book="${book}" title="${counts[book]} logged ${counts[book]===1?'bet':'bets'} on ${name}">${name} <b>${counts[book]}</b></span>`).join('');
    button.setAttribute('aria-label',gameLabel(game)+(books.length?'. Logged bets: '+books.map(([book,name])=>`${name} ${counts[book]}`).join(', '):''));
  }
}
function renderTonight() {
  syncPoints();
  const rail=$('tonight-games'),scrollLeft=rail.scrollLeft;
  const focusedGame=document.activeElement?.closest('#tonight-games [data-game]')?.dataset.game;
  setIdentityHTML(rail,(slate?.games||[]).map(game=>`<button class="tonight-game ${game.id===state.game?'selected':''}" data-game="${escape(game.id)}" aria-pressed="${game.id===state.game}" aria-label="${escape(gameLabel(game))}"><span class="game-matchup">${matchupIdentity(game,{size:32,priority:game.id===state.game})}</span><span class="game-time ${game.status===2?'live':''}">${escape(gameTime(game))}${game.status===2||game.status===3?` · ${escape(game.away.score)}–${escape(game.home.score)}`:''}</span><span class="game-bets" hidden></span></button>`).join(''));
  renderScheduleBets();
  $('tonight-games').querySelectorAll('[data-game]').forEach(button=>button.addEventListener('click',()=>chooseGame(button.dataset.game)));
  rail.scrollLeft=scrollLeft;updateScheduleNavigation();
  if(focusedGame)rail.querySelector(`[data-game="${CSS.escape(focusedGame)}"]`)?.focus({preventScroll:true});
}
async function loadTonight() {
  if(slateLoading)return;
  slateLoading=true;slateAttempt=Date.now();
  $('slate-retry').disabled=true;
  $('slate-retry').textContent='↻ Checking games…';
  $('slate-status').hidden=Boolean(slate?.games?.length&&slate.date===torontoDate());
  $('slate-status').textContent='Loading tonight’s NBA schedule…';
  try {
    const response=await fetch('/api/tonight',{cache:'no-store',signal:AbortSignal.timeout(25000)});const data=await response.json();
    if(!response.ok)throw new Error(data.error||'Tonight’s schedule could not load.');
    if(data.date!==torontoDate()||!Array.isArray(data.games))throw new Error('Tonight’s schedule needs a fresh update. Retry shortly.');
    slate=data;slateFailed=false;
    const date=new Date(data.date+'T12:00:00Z').toLocaleDateString('en-CA',{weekday:'short',month:'short',day:'numeric',timeZone:'America/Toronto'});
    $('slate-date').textContent=`${date} · ${data.games.length} ${data.games.length===1?'game':'games'} · ET`;
    $('slate-status').textContent=data.stale?'Showing a saved schedule for tonight. NBA Stats could not refresh it.':data.games.length?'Choose a matchup to browse both teams’ players.':'No NBA games are scheduled tonight.';
    $('slate-status').hidden=Boolean(data.games.length&&!data.stale);
    const nextGame=nextMatchup(state.game,data.games,{keepFinished:explicitGame===state.game});
    if(nextGame&&nextGame!==state.game){void chooseGame(nextGame,{automatic:true});}
    else if(state.game){
      const game=data.games.find(game=>game.id===state.game);
      if(!game){++rosterVersion;rosterController?.abort();selectedRoster=null;$('matchup-rosters').hidden=true;renderMatchupContext();syncURL();}
      else if(selectedRoster?.game.id===game.id){selectedRoster.game=game;renderMatchupContext();}
      else void chooseGame(state.game,{automatic:true});
    }
    document.dispatchEvent(new CustomEvent('courtside:slate',{detail:contextValidity(state.game,slate.games)}));renderTonight();
  } catch(error) {
    slateFailed=true;
    if(slate&&slate.date!==torontoDate()){
      slate=null;++rosterVersion;rosterController?.abort();selectedRoster=null;
      $('matchup-rosters').hidden=true;$('slate-date').textContent='America/Toronto · Eastern time';
      renderMatchupContext();renderTonight();syncURL();
    }
    $('slate-status').textContent=(error.name==='TimeoutError'?'NBA Stats is taking too long to load tonight’s schedule.':error.message)+' Use Refresh games to retry.';
    $('slate-status').hidden=false;
  } finally {
    slateLoading=false;
    $('slate-retry').disabled=false;
    $('slate-retry').textContent='↻ Refresh games';
  }
}
function maybeRefreshTonight(){
  if(document.visibilityState!=='hidden'&&scheduleRefreshDue(slate,slateAttempt,slateFailed))void loadTonight();
}
async function chooseGame(gameId,{automatic=false}={}) {
  if(!automatic)explicitGame=gameId;
  const game=slate?.games.find(game=>game.id===gameId);if(!game)return;
  const version=++rosterVersion;
  rosterController?.abort();rosterController=new AbortController();
  selectedRoster=null;state.game=gameId;syncURL();renderTonight();renderMatchupContext();
  if(game.status===3){$('matchup-rosters').hidden=true;return;}
  if(report?.segments?.some(segment=>segment.label.startsWith('Tonight vs ')))void update();
  $('matchup-rosters').hidden=false;
  $('roster-title').textContent=`${game.away.abbreviation} @ ${game.home.abbreviation}`;
  $('roster-description').textContent='Loading current-season rosters…';
  $('roster-teams').innerHTML='<div class="roster-loading">Loading players from NBA Stats…</div>';
  try {
    const response=await fetch('/api/game-roster?'+new URLSearchParams({game:gameId}),{signal:rosterController.signal});
    const data=await response.json();if(!response.ok)throw new Error(data.error||'The matchup roster could not load.');
    if(version!==rosterVersion)return;
    selectedRoster=data;
    for(const side of data.teams)for(const member of side.players)if(!directory.some(player=>String(player.id)===member.id))directory.push({id:Number(member.id),full_name:member.name,is_active:true});
    $('roster-description').textContent=`${data.season} rosters · Select a player to open their averages.`;
    $('roster-teams').innerHTML=data.teams.map(side=>`<section class="roster-team"><div class="roster-team-heading">${teamLogo(side.team,{size:36,priority:true})}<div><h3>${escape(side.team.name)}</h3><small>${side.side==='home'?'Home':'Away'} · ${side.players.length} players${side.stale?' · saved roster':''}</small></div></div>${side.error?`<p class="roster-error">${escape(side.error)}</p>`:side.players.length?`<div class="roster-player-grid">${side.players.map(member=>`<button class="roster-player" data-roster-player="${escape(member.id)}" aria-pressed="${member.id===state.player}"><span class="roster-jersey">${member.jersey?'#'+escape(member.jersey):'—'}</span><span class="roster-player-name">${playerAvatar({id:member.id,name:member.name},{size:24})}<span>${escape(member.name)}</span></span><small>${escape(member.position)}</small></button>`).join('')}</div>`:'<p class="roster-error">No main-roster players were returned for this team.</p>'}</section>`).join('');
    $('roster-teams').querySelectorAll('[data-roster-player]').forEach(button=>button.addEventListener('click',()=>openResearch(button.dataset.rosterPlayer,state.prop)));
    renderMatchupContext();
    if(matchupContext())await update();
  } catch(error) {
    if(error.name==='AbortError'||version!==rosterVersion)return;
    $('roster-description').textContent='Player research is still available from the navigation.';
    $('roster-teams').innerHTML=`<p class="roster-error">${escape(error.message)}</p><button id="roster-retry" class="button-outline">Retry rosters</button>`;
    $('roster-retry').addEventListener('click',()=>chooseGame(gameId));
  }
}
function renderControls() {
  $('player-name').textContent=player()?.full_name||'Choose a player';
  setIdentityHTML($('player-initials'),playerAvatar({id:state.player,name:player()?.full_name},{size:48,priority:true}));
  for(const [id,key] of [['season','season'],['season-type','type'],['venue','venue'],['opponent','opponent'],['prop-line','line']]) $(id).value=state[key];
  document.querySelectorAll('[data-window]').forEach(b=>{b.classList.toggle('active',b.dataset.window===state.window);b.setAttribute('aria-pressed',String(b.dataset.window===state.window));});
  $('metric-list').innerHTML=METRICS.map(([id,name,icon],i)=>`${i===4?'<div class="metric-divider">COMBO STATS</div>':''}${i===8?'<div class="metric-divider">MORE STATS</div>':''}<button class="metric-button ${id===state.metric?'active':''}" data-metric="${id}" aria-pressed="${id===state.metric}"><span class="metric-icon" aria-hidden="true">${icon}</span>${name}</button>`).join('');
  $('metric-list').querySelectorAll('button').forEach(b=>b.addEventListener('click',()=>{state.metric=b.dataset.metric;state.line='';update();}));
  $('metric-title').innerHTML=escape(metricName())+' <span>overview</span>';
  $('metric-unit').textContent=shortMetric(); $('line-unit').textContent=shortMetric();
  $('chart-title').textContent='Game-by-game '+metricName().toLowerCase();
  $('log-season').textContent=state.season.replace('-','–')+' · '+state.type;
  $('prop-line').placeholder=state.metric==='PTS'?'e.g. 19.5':state.metric==='PRA'?'e.g. 29.5':'e.g. 4.5';
  renderMatchupContext();
}
async function update(refresh=false) {
  syncURL();
  if(state.view!=='research')return;
  renderControls();
  const nextReportKey=JSON.stringify([state.player,state.season,state.type,state.metric,state.window,state.venue,state.opponent,state.line,matchupContext()?.opponent.abbreviation]);
  if(nextReportKey!==reportStateKey){report=null;renderReport();}
  const version=++requestVersion;
  requestController?.abort();requestController=new AbortController();
  document.body.classList.add('loading');$('refresh').disabled=true;$('export').disabled=true;
  setStatus('Loading '+(player()?.full_name||'player')+' · '+state.season+' '+state.type.toLowerCase()+' from NBA Stats…');
  try {
    const params=new URLSearchParams(state);if(refresh)params.set('refresh','1');
    const context=matchupContext();if(context)params.set('compareOpponent',context.opponent.abbreviation);
    const response=await fetch('/api/analyze?'+params,{signal:requestController.signal});
    const data=await response.json();if(!response.ok)throw new Error(data.error||'Unable to load this game log.');
    if(version!==requestVersion)return;
    report=data;reportStateKey=nextReportKey;renderReport();
    const count=data.seasonGames;
    let message=count?`${count} games played in ${state.season} ${state.type.toLowerCase()} · DNPs excluded · Source: NBA Stats via nba_api`:`No completed ${state.type.toLowerCase()} games found for this player in ${state.season}. Try another season or competition.`;
    if(data.warning)message=data.warning;
    else if(data.summary.n>0&&data.summary.n<5)message+=' · Small sample: fewer than 5 games';
    setStatus(message,Boolean(data.stale));
    const timestamp=new Date(data.fetchedAt).toLocaleString('en-CA',{month:'short',day:'numeric',hour:'numeric',minute:'2-digit',timeZone:'America/Toronto'});
    $('data-timestamp').textContent=`NBA Stats · Fetched ${timestamp} ET${data.cached?' · cached':''}`;
  } catch(error) {
    if(error.name==='AbortError')return;
    if(version!==requestVersion)return;
    report=null;renderReport();setStatus(error.message,true);
  } finally {
    if(version===requestVersion){document.body.classList.remove('loading');$('refresh').disabled=false;$('export').disabled=!report?.games?.length;}
  }
}
function renderReport() {
  const summary=report?.summary||{n:0,mean:null,median:null,low:null,high:null,averages:{},overPct:null};
  $('average').textContent=fixed(summary.mean);
  $('median').textContent=fixed(summary.median);
  $('range').textContent=summary.n?`${fixed(summary.low,0)}–${fixed(summary.high,0)}`:'—';
  $('sample-n').textContent=report?String(summary.n):'—';
  $('sample-detail').textContent=summary.n?`Across ${summary.n} ${summary.n===1?'game':'games'} played`:'No games in this sample';
  $('minutes-detail').textContent=summary.n?`${fixed(summary.averages.MIN)} minutes / game`:'DNPs excluded';
  const games=report?.games||[];
  const newest=games[0]; const oldest=games.at(-1);
  setIdentityHTML($('player-context'),(newest?teamBadge(newest.team,{size:22})+' · ':'')+escape((player()?.full_name||'PLAYER PERFORMANCE').toUpperCase()));
  const profile=$('research-profile-context');if(profile)setIdentityHTML(profile,(newest?teamBadge(newest.team,{size:24}):'')+'<span>'+escape(metricName()+' · '+state.season+' '+state.type)+'</span>');
  $('chart-subtitle').textContent=games.length?`${dateLabel(oldest.date)} → ${dateLabel(newest.date)} · oldest to newest`:'Oldest → most recent';
  $('game-count').textContent=games.length?`(${games.length})`:'';
  const hasLine=state.line!==''&&Number.isFinite(Number(state.line));
  $('line-legend').hidden=!hasLine;
  $('hit-rate').textContent=hasLine&&summary.n?`${fixed(summary.overPct,0)}% over`:'—';
  $('hit-detail').textContent=hasLine&&summary.n?`${summary.over} over · ${summary.under} under · ${summary.push} push`:'Enter a line to compare';
  $('result-heading').textContent=hasLine?`VS ${state.line} ${shortMetric()}`:'VS LINE';
  renderChart(games,summary,hasLine);
  const currentLabel=state.window==='0'?'Season':'Last '+state.window;
  $('segments-body').innerHTML=(report?.segments||[]).map(s=>`<tr class="${s.label===currentLabel?'highlight':''}"><td>${escape(s.label)}</td><td>${s.n}</td>${['PTS','REB','AST','FG3M','PRA','MIN'].map(m=>`<td>${fixed(s.averages[m])}</td>`).join('')}<td>${hasLine&&s.n?`${fixed(s.overPct,0)}% <span style="color:#a0a894">(${s.over}/${s.n})</span>`:'—'}</td></tr>`).join('')||'<tr class="no-data-row"><td colspan="9">Load a player’s game log to compare segments.</td></tr>';
  $('games-body').innerHTML=games.map(g=>{
    const outcome=hasLine?(g[state.metric]>Number(state.line)?'Over':g[state.metric]<Number(state.line)?'Under':'Push'):'';
    return `<tr><td>${dateLabel(g.date)}<span style="font-size:7px;margin-left:5px;color:#b2b9a7">${g.date.slice(0,4)}</span></td><td><a href="https://www.nba.com/game/${encodeURIComponent(g.id)}/box-score" target="_blank" rel="noreferrer">${escape(g.matchup)}</a></td><td>${escape(g.result||'—')}</td>${['MIN','PTS','REB','AST','FG3M','PRA'].map(m=>`<td class="${m===state.metric?'selected-value':''}">${fixed(g[m],m==='MIN'&&g[m]%1?1:0)}</td>`).join('')}<td>${outcome?`<span class="result ${outcome.toLowerCase()}">${outcome}</span>`:'—'}</td></tr>`;
  }).join('')||`<tr class="no-data-row"><td colspan="10">${report?'No games match these filters. Try a different season, venue, or opponent.':'Waiting for NBA game data.'}</td></tr>`;
}
function renderChart(games,summary,hasLine) {
  if(!games.length){$('chart').innerHTML='<div class="empty-chart">'+(report?'No games in this sample.<br>Adjust the filters to explore another segment.':'Choose a player to explore their game log.')+'</div>';$('chart').setAttribute('aria-label','No game data loaded');return;}
  const data=[...games].reverse();
  const mobileChart=matchMedia('(max-width: 900px)').matches;
  const width=Math.max(300,$('chart').clientWidth,mobileChart?data.length*44+46:0),height=mobileChart?240:width<600?210:240,left=32,right=14,top=30,bottom=35,plotH=height-top-bottom,plotW=width-left-right;
  $('chart').setAttribute('role',mobileChart?'group':'img');
  const cap=Math.max(...data.map(g=>g[state.metric]),hasLine?Number(state.line):0,1)*1.18;
  const max=Math.max(5,Math.ceil(cap/5)*5);
  const y=v=>top+plotH-v/max*plotH;
  const gap=plotW/data.length,barWidth=Math.min(33,gap*.55);
  let svg=`<svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="xMidYMid meet" role="presentation" ${mobileChart?`style="width:${width}px;max-width:none"`:''}>`;
  for(let i=0;i<=4;i++){const v=max/4*i;svg+=`<line class="grid-line" x1="${left}" x2="${width-right}" y1="${y(v)}" y2="${y(v)}"/><text x="${left-10}" y="${y(v)+3}" text-anchor="end">${v%1?fixed(v,1):v}</text>`;}
  data.forEach((g,i)=>{
    const x=left+gap*i+gap/2;
    const value=g[state.metric];
    const outcome=hasLine?(value>Number(state.line)?'above':value<Number(state.line)?'below':''):i===data.length-1?'latest':'';
    svg+=`<g data-chart-game="${i}" tabindex="0" role="button" aria-label="${escape(dateLabel(g.date)+' · '+g.matchup+' · '+fixed(value,1)+' '+shortMetric())}"><rect class="chart-bar ${outcome}" x="${x-barWidth/2}" y="${y(value)}" width="${barWidth}" height="${Math.max(1,plotH-(y(value)-top))}" rx="3"><title>${escape(dateLabel(g.date)+' · '+g.matchup+' · '+fixed(value,1)+' '+shortMetric())}</title></rect>${mobileChart?`<rect class="chart-hit" x="${left+gap*i}" y="${top}" width="${gap}" height="${plotH}" fill="transparent"/>`:''}</g>`;
    if(data.length<=(width<500?10:20))svg+=`<text class="value-label" x="${x}" y="${y(value)-8}" text-anchor="middle">${value%1?fixed(value):value}</text>`;
    if(i%Math.ceil(data.length/(width<500?7:12))===0||i===data.length-1)svg+=`<text x="${x}" y="${height-20}" text-anchor="middle" style="font-size:${mobileChart?12:9}px">${escape(g.opponent)}</text>`;
  });
  svg+=`<line class="average-line" x1="${left}" x2="${width-right}" y1="${y(summary.mean)}" y2="${y(summary.mean)}"/>`;
  if(hasLine)svg+=`<line class="prop-line" x1="${left}" x2="${width-right}" y1="${y(Number(state.line))}" y2="${y(Number(state.line))}"/>`;
  svg+='</svg>';
  let detail=$('chart-touch-detail');if(!detail){detail=document.createElement('p');detail.id='chart-touch-detail';detail.className='chart-touch-detail';detail.setAttribute('role','status');$('chart').after(detail);}
  detail.textContent=mobileChart?'Tap a bar for game details. Swipe the chart for more games.':'';
  $('chart').innerHTML=svg;
  const showGame=event=>{const bar=event.target.closest('[data-chart-game]');if(!bar)return;detail.textContent=bar.getAttribute('aria-label');};
  $('chart').onclick=showGame;$('chart').onfocusin=showGame;$('chart').onkeydown=event=>{if(['Enter',' '].includes(event.key)){event.preventDefault();showGame(event);}};
  $('chart').setAttribute('aria-label',`${metricName()} across ${games.length} games. Average ${fixed(summary.mean)}, low ${summary.low}, high ${summary.high}.`);
}
async function loadDirectory(){
  if(directoryReady)return;
  if(directoryPromise)return directoryPromise;
  directoryError='';
  directoryPromise=(async()=>{
    try{
      const response=await fetch('/api/players',{signal:AbortSignal.timeout(25000)});
      if(!response.ok)throw new Error('Player directory could not load.');
      const data=await response.json();
      if(!Array.isArray(data.players))throw new Error('Player directory could not load.');
      const merged=new Map(directory.map(p=>[String(p.id),p]));
      for(const p of data.players)merged.set(String(p.id),p);
      directory=[...merged.values()].sort((a,b)=>a.full_name.localeCompare(b.full_name));directoryReady=true;
      if(state.view==='research')renderControls();
    }catch(error){directoryError=error.name==='TimeoutError'?'Player search is taking too long.':error.message;}
    finally{directoryPromise=null;if($('player-dialog').open)renderPlayers();}
  })();
  return directoryPromise;
}
function renderPlayers() {
  if(!directoryReady){
    $('directory-note').textContent=directoryError||'Loading player search…';
    $('player-results').innerHTML=directoryError?'<button type="button" id="directory-retry" class="button-outline">Retry player search</button>':'<div class="empty-chart">Loading players…</div>';
    $('directory-retry')?.addEventListener('click',()=>{void loadDirectory();renderPlayers();});return;
  }
  const query=$('player-search').value.trim().toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'');
  const active=$('active-only').checked;
  const results=directory.filter(p=>(!active||p.is_active)&&p.full_name.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').includes(query));
  const visible=results.slice(0,100);
  $('player-results').innerHTML=visible.map(p=>`<button class="player-result" data-player="${p.id}">${escape(p.full_name)}<span>${p.is_active?'ACTIVE':'HISTORICAL'} ↗</span></button>`).join('')||'<div class="empty-chart">No matching players.</div>';
  $('directory-note').textContent=`${results.length} matches${results.length>100?' · first 100 shown; keep typing':''} · nba_api player directory`;
  $('player-results').querySelectorAll('button').forEach(b=>b.addEventListener('click',()=>{state.player=b.dataset.player;$('player-dialog').close();update();}));
}
function loadWatchlist() {try{const saved=JSON.parse(localStorage.getItem('courtside-watchlist-v1')||'[]');watchlist=Array.isArray(saved)?saved.filter(s=>s&&s.config&&typeof s.name==='string').slice(0,40):[];}catch{watchlist=[];}$('watchlist-count').textContent=watchlist.length;}
function persistWatchlist() {try{localStorage.setItem('courtside-watchlist-v1',JSON.stringify(watchlist));$('watchlist-count').textContent=watchlist.length;return true;}catch{notify('Browser storage is unavailable.');return false;}}
function renderWatchlist() {
  $('watchlist-items').innerHTML=watchlist.map((item,i)=>`<div class="watch-item"><button data-load="${i}"><strong>${escape(item.name)}</strong><small>${escape(item.config.season)} · ${escape(METRICS.find(m=>m[0]===item.config.metric)?.[1]||item.config.metric)} · ${item.config.window==='0'?'season':'L'+escape(item.config.window)}${item.config.line!==''?' · line '+escape(item.config.line):''}${item.config.venue!=='all'?' · '+escape(item.config.venue):''}${item.config.opponent?' · vs '+escape(item.config.opponent):''} · ${escape(item.config.type)}</small></button><button data-delete="${i}" aria-label="Remove ${escape(item.name)} from watchlist">×</button></div>`).join('')||'<div class="empty-chart">Save a player and their filters to return to them here.</div>';
  $('watchlist-items').querySelectorAll('[data-load]').forEach(b=>b.addEventListener('click',()=>{const selected=watchlist[Number(b.dataset.load)],view=state.view;state={...INITIAL,...selected.config,view};$('watchlist-dialog').close();openResearch();if(state.game&&slate?.games.some(game=>game.id===state.game))void chooseGame(state.game);else{state.game='';selectedRoster=null;$('matchup-rosters').hidden=true;renderTonight();renderMatchupContext();syncURL();}}));
  $('watchlist-items').querySelectorAll('[data-delete]').forEach(b=>b.addEventListener('click',()=>{watchlist.splice(Number(b.dataset.delete),1);persistWatchlist();renderWatchlist();}));
}
function exportCSV() {
  if(!report?.games.length)return;
  const fields=['date','matchup','venue','opponent','result','MIN','PTS','REB','AST','FG3M','PRA','PR','PA','RA','STL','BLK','TOV'];
  const quote=v=>'"'+String(v??'').replace(/"/g,'""')+'"';
  const rows=[['player','season','competition','source','fetched_at',...fields],...report.games.map(g=>[player()?.full_name,state.season,state.type,report.source,report.fetchedAt,...fields.map(k=>g[k])])];
  const csv=rows.map(r=>r.map(quote).join(',')).join('\r\n');
  const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8;'}));
  const a=document.createElement('a');a.href=url;a.download=`courtside-${(player()?.full_name||'player').replace(/[^a-z0-9]/gi,'-')}-${state.season}.csv`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
async function init() {
  new ResizeObserver(entries=>{
    const height=entries[0].borderBoxSize?.[0]?.blockSize||entries[0].target.getBoundingClientRect().height;
    document.documentElement.style.setProperty('--topbar-height',height+'px');
  }).observe(document.querySelector('.topbar'));
  $('builder-open').addEventListener('click',()=>switchView('builder'));
  $('research-open').addEventListener('click',()=>openResearch());
  $('research-back').addEventListener('click',()=>switchView('builder'));
  $('points-history-label').addEventListener('click',()=>openResearch());
  $('slate-retry').addEventListener('click',loadTonight);
  $('slate-prev').addEventListener('click',()=>scrollSchedule(-1));
  $('slate-next').addEventListener('click',()=>scrollSchedule(1));
  $('tonight-games').addEventListener('scroll',updateScheduleNavigation,{passive:true});
  $('tonight-games').addEventListener('keydown',event=>{
    if(event.target!==$('tonight-games')||!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
    event.preventDefault();
    if(event.key==='ArrowLeft'||event.key==='ArrowRight')scrollSchedule(event.key==='ArrowRight'?1:-1);
    else $('tonight-games').scrollTo({left:event.key==='Home'?0:$('tonight-games').scrollWidth,behavior:'instant'});
  });
  new ResizeObserver(updateScheduleNavigation).observe($('schedule-rail'));
  $('back-matchups').addEventListener('click',()=>{switchView('builder');document.querySelector('.tonight-section').scrollIntoView({behavior:'smooth',block:'start'});});
  $('roster-close').addEventListener('click',()=>{++rosterVersion;rosterController?.abort();state.game='';selectedRoster=null;$('matchup-rosters').hidden=true;renderTonight();update();});
  $('matchup-opponent').addEventListener('click',()=>{const context=matchupContext();if(context){state.opponent=context.opponent.abbreviation;update();}});
  $('matchup-venue').addEventListener('click',()=>{const context=matchupContext();if(context){state.venue=context.side;update();}});
  $('player-open').addEventListener('click',()=>{void loadDirectory();renderPlayers();$('player-dialog').showModal();$('player-search').focus();});
  $('player-search').addEventListener('input',renderPlayers);$('active-only').addEventListener('change',renderPlayers);
  document.querySelectorAll('.close-dialog').forEach(b=>b.addEventListener('click',()=>b.closest('dialog').close()));
  document.querySelectorAll('dialog').forEach(d=>d.addEventListener('click',e=>{if(e.target===d){const r=d.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)d.close();}}));
  $('watchlist-open').addEventListener('click',()=>{renderWatchlist();$('watchlist-dialog').showModal();});
  $('save-watch').addEventListener('click',()=>{if(!player())return;const key=configKey(state);if(watchlist.some(x=>configKey(x.config)===key)){notify('These filters are already on your watchlist.');return;}if(watchlist.length>=40){notify('Your watchlist holds up to 40 entries.');return;}watchlist.unshift({name:player().full_name,config:{...state}});if(persistWatchlist())notify('Added to your watchlist.');});
  $('refresh').addEventListener('click',()=>update(true));$('export').addEventListener('click',exportCSV);
  for(const [id,key] of [['season','season'],['season-type','type'],['venue','venue'],['opponent','opponent']]) $(id).addEventListener('change',()=>{state[key]=$(id).value;update();});
  document.querySelectorAll('[data-window]').forEach(b=>b.addEventListener('click',()=>{state.window=b.dataset.window;update();}));
  $('prop-line').addEventListener('input',()=>{clearTimeout(lineTimer);lineTimer=setTimeout(()=>{if(!$('prop-line').validity.valid){notify('Enter a line between 0 and 1000.');return;}state.line=$('prop-line').value;update();},500);});
  new ResizeObserver(()=>{if(report)renderChart(report.games,report.summary,state.line!==''&&Number.isFinite(Number(state.line)));}).observe($('chart'));
  loadWatchlist();
  try {
    const r=await fetch('/api/bootstrap',{signal:AbortSignal.timeout(25000)});if(!r.ok)throw new Error('App configuration could not load. Refresh to retry.');const d=await r.json();
    teamList=d.teams;
    const currentYear=Number(d.currentSeason.slice(0,4));
    $('season').innerHTML=Array.from({length:15},(_,i)=>{const y=currentYear-i;const season=`${y}-${String(y+1).slice(-2)}`;return `<option value="${season}">${season}${i===0?' · current':''}</option>`;}).join('');
    $('opponent').innerHTML='<option value="">All opponents</option>'+[...teamList].sort((a,b)=>a.full_name.localeCompare(b.full_name)).map(t=>`<option value="${t.abbreviation}">${escape(t.full_name)}</option>`).join('');
    function readURLState(){
      const url=new URLSearchParams(location.search);
      state={...INITIAL,...Object.fromEntries(Object.entries(resolveContext(location.search,readContext().value)).filter(([k])=>Object.hasOwn(INITIAL,k))),season:`${currentYear-1}-${String(currentYear).slice(-2)}`};
      for(const key of Object.keys(INITIAL))if(url.has(key))state[key]=url.get(key);
      if(!/^\d+$/.test(state.player)||(directoryReady&&!directory.some(p=>String(p.id)===state.player)))state.player=INITIAL.player;
      if(!METRICS.some(m=>m[0]===state.metric))state.metric='PTS';
      if(![...$('season').options].some(o=>o.value===state.season))state.season=`${currentYear-1}-${String(currentYear).slice(-2)}`;
      if(!d.propCategories.some(c=>c.metric===state.prop))state.prop='PTS';
      if(!d.sportsbooks.some(book=>book.key===state.book))state.book='fanduel';
      if(state.view!=='research')state.view='builder';
    }
    readURLState();renderView();
    setupPoints({categories:d.propCategories,sportsbooks:d.sportsbooks,getState:()=>state,getGames:()=>slate?.games||null,notify,onBetsChange:updateScheduleBets,onBook:book=>{state.book=book;syncURL();},onCategory:(metric,preferCache=false)=>{state.prop=metric;syncURL(preferCache);},onResearch:openResearch});
    setupSlateBoost({getGames:()=>slate?.games||[],notify,onBook:book=>{state.book=book;syncURL();},onView:(gameId,book)=>{state.book=book;switchView('builder');void chooseGame(gameId);}});
    setupMobileShell({getState:()=>state,getGames:()=>slate?.games||null,onNavigate:view=>view==='research'?openResearch():switchView('builder')});
    window.addEventListener('popstate',()=>{
      const previousView=state.view;readURLState();renderView();renderTonight();void update();
      if(state.game&&selectedRoster?.game.id!==state.game)void chooseGame(state.game);
      if(state.view==='builder'&&previousView==='research')window.scrollTo({top:builderScroll,behavior:'instant'});
      else if(state.view==='research'&&previousView==='builder')window.scrollTo({top:0,behavior:'instant'});
    });
    void loadTonight();
    setInterval(maybeRefreshTonight,30000);
    document.addEventListener('visibilitychange',maybeRefreshTonight);
    window.addEventListener('focus',maybeRefreshTonight);
    if(state.view==='research')void loadDirectory();
    await update();
  } catch(error){setStatus(error.message,true);$('points-status').textContent=error.message;$('points-alert').textContent=error.message;$('points-alert').hidden=false;renderControls();renderReport();}
}
init();
