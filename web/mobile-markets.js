// Mobile presentation only. Boards, selections, prices and estimates stay in points.js.
const $=id=>document.getElementById(id);
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export const mobileBetting=matchMedia('(max-width: 900px)');
const primary=['PTS','REB','AST','FG3M'];
const names={PTS:'Player Points X+',REB:'Player Rebounds X+',AST:'Player Assists X+',FG3M:'Player Threes X+'};
export function setupMobileMarkets(config){
 const grid=$('points-grid-wrap'),controls=document.querySelector('.points-board-controls');
 const host=document.createElement('section');host.id='mobile-markets';host.setAttribute('aria-label','Player milestone markets');
 $('parlay-lab').before(host);
 const toolbar=document.createElement('div');toolbar.className='mobile-builder-toolbar';document.querySelector('.points-panel').prepend(toolbar);
 const parking=document.createElement('div');parking.hidden=true;host.append(parking);
 const more=document.createElement('details');more.className='mobile-more-markets';more.innerHTML='<summary>Additional markets</summary>';host.append(more);
 const tools=document.createElement('details');tools.className='mobile-market-options';tools.innerHTML='<summary>Market filters &amp; odds format</summary><p class="mobile-market-key">Review estimates have weaker support. Model edge requires the existing evidence and price checks; it does not establish profitability. Saved prices are references. Tap a player for estimates, availability and research.</p>';
 const reveal=document.createElement('button');reveal.type='button';reveal.className='mobile-market-all';
 const hint=document.createElement('p');hint.className='mobile-grid-hint';hint.textContent='Swipe odds ↔ · Tap player for details';
 const origin=new Map();
 const bookmark=el=>{const mark=document.createComment('mobile presentation position');el.before(mark);origin.set(el,mark);return el;};
 [grid,controls,document.querySelector('.sportsbook-control'),document.querySelector('.points-actions'),$('live-game'),$('matchup-rosters')].forEach(bookmark);
 const restore=el=>origin.get(el).after(el);
 const saved=history.state?.courtsideMarket;
 let open=Object.hasOwn(history.state||{},'courtsideMarket')?saved:new URLSearchParams(location.search).has('prop')?config.getState().prop:null;
 let signature='',activeInfo=null,infoTarget=null;
 const expandedPlayers=new Set(),scrolls=new Map();
 const context=()=>{const s=config.getState();return [s.game,s.book,s.season,s.type,s.prop].join('|');};
 let lastContext=context();
 const articles=new Map();
 const save=()=>history.replaceState({...history.state,courtsideMarket:open},'',location.href);
 function build(){
  const categories=config.getCategories(),next=categories.map(c=>c.metric+':'+c.label).join('|');
  if(signature===next)return;signature=next;
  for(const a of articles.values())a.remove();articles.clear();
  for(const c of categories){
   const a=document.createElement('article');a.className='mobile-market';a.dataset.market=c.metric;
   a.innerHTML=`<h3 class="mobile-market-disclosure"><button type="button" class="mobile-market-toggle" data-market-toggle="${esc(c.metric)}" id="market-toggle-${esc(c.metric)}" aria-expanded="false" aria-controls="market-body-${esc(c.metric)}"><span>${esc(names[c.metric]||'Player '+c.label+' X+')}<small class="mobile-market-count">Not loaded</small></span><span class="mobile-market-chevron" aria-hidden="true">⌄</span></button></h3><h3 class="mobile-market-heading" id="market-heading-${esc(c.metric)}">${esc(names[c.metric]||'Player '+c.label+' X+')}</h3><div class="mobile-market-body" id="market-body-${esc(c.metric)}" role="region" aria-labelledby="market-heading-${esc(c.metric)}" hidden></div>`;
   if(primary.includes(c.metric))host.insertBefore(a,more);else more.append(a);
   articles.set(c.metric,a);
  }
 }
 function sync(){
  if(!mobileBetting.matches){if(activeInfo)renderInfo();return;}
  build();
  const metric=config.getState().prop;
  open=metric; // The stat chips own market selection; there is no accordion state.
  if(open&&!articles.has(open))open=null;
  const id=context();
  if(lastContext!==id){scrolls.set(lastContext,grid.scrollLeft);activeInfo=null;lastContext=id;}
  let selected=null;
  for(const [key,a]of articles){
   const b=config.getBoard(key),rows=b?.rows||[],people=new Set(rows.map(r=>r.playerId||r.name)).size;
   const stale=rows.length&&rows.some(r=>!config.available(r));
   const count=config.getSession?.().parked?(rows.length?`${people} players · ${rows.length} saved lines`:'No saved prices'):!b?'Not loaded':b.status==='error'?'Unavailable · tap to retry':b.status==='loading'?`Loading · ${people} players so far`:rows.length?`${people} players · ${rows.length} lines${stale?' · saved prices':''}`:b.emptyConfirmed?'No offers confirmed':'No offers received · coverage unconfirmed';
   a.querySelector('.mobile-market-count').textContent=count;
   const expanded=open===key;
   a.querySelector('button').setAttribute('aria-expanded',String(expanded));a.querySelector('.mobile-market-body').hidden=!expanded;a.classList.toggle('is-open',expanded);
   if(expanded)selected=a.querySelector('.mobile-market-body');
  }
  if(selected){
   if(!selected.contains(grid)){tools.append(controls);selected.append(tools,grid,hint,reveal);grid.scrollLeft=scrolls.get(id)||0;}
   if(!primary.includes(open))more.open=true;
   const all=true; // Market browsing always renders every supplied player; suggestion previews are separate.
grid.classList.toggle('mobile-grid-preview',!all);grid.querySelectorAll('tbody>tr[data-market-player]').forEach((row,i)=>row.classList.toggle('mobile-preview-hidden',!all&&i>=5));
   const count=grid.querySelectorAll('tbody>tr:not(.mobile-evidence-row)').length;
   reveal.hidden=true;reveal.textContent=all?'Show fewer players':`See all ${count} players`;
   reveal.setAttribute('aria-expanded',String(all));
  }else if(!parking.contains(grid)){parking.append(grid,tools,hint,reveal);}
  $('points-results').setAttribute('role','region');$('points-results').setAttribute('aria-label','Suggested legs and player milestone markets');$('points-results').removeAttribute('aria-labelledby');
  if(activeInfo)renderInfo();
  save();
 }
 function activate(metric,button){
  scrolls.set(lastContext,grid.scrollLeft);
  open=open===metric?null:metric;activeInfo=null;
  save();
  if(open)config.onOpen(metric);
  sync();
  if(open)requestAnimationFrame(()=>button.scrollIntoView({block:'start',behavior:'instant'}));
 }
 host.addEventListener('click',event=>{const button=event.target.closest('[data-market-toggle]');if(button)activate(button.dataset.marketToggle,button);});
 reveal.addEventListener('click',()=>{activeInfo=null;grid.querySelector('.mobile-evidence-row')?.remove();const id=context();if(expandedPlayers.has(id))expandedPlayers.delete(id);else expandedPlayers.add(id);sync();});
 grid.addEventListener('scroll',()=>{if(mobileBetting.matches)scrolls.set(context(),grid.scrollLeft);},{passive:true});
 function renderInfo(){
  const restoreFocus=!!grid.querySelector('[data-evidence-target]:focus'),left=grid.scrollLeft;
  grid.querySelector('.mobile-evidence-row')?.remove();
  const source=grid.querySelector(`[data-market-info="${CSS.escape(activeInfo)}"]`)?.closest('tr');
  if(!source){activeInfo=null;return;}
  const rows=config.getRows().filter(r=>String(r.playerId||r.name)===activeInfo).sort((a,b)=>a.threshold-b.threshold);
  if(!rows.length){activeInfo=null;return;}
  const r=rows.find(r=>r.id===(infoTarget||config.infoDefault?.(rows)))||rows[0];infoTarget=r.id;
  const tr=document.createElement('tr');tr.className='mobile-evidence-row';
  tr.innerHTML=`<td colspan="${grid.querySelectorAll('thead th').length}"><section class="mobile-evidence-panel" aria-label="Model evidence for ${esc(r.name)}"><div class="mobile-evidence-heading"><strong>${esc(r.name)}</strong><button type="button" data-evidence-close aria-label="Close model evidence">×</button></div><label>Milestone evidence<select data-evidence-target aria-label="Milestone evidence for ${esc(r.name)}">${rows.map(row=>`<option value="${esc(row.id)}" ${row.id===r.id?'selected':''}>${row.threshold}+ ${esc(config.unit(row))} · ${esc(config.price(row))}</option>`).join('')}</select></label>${config.info(r)}</section></td>`;
  source.after(tr);updateWidth();grid.scrollLeft=left;if(restoreFocus)tr.querySelector('[data-evidence-target]')?.focus({preventScroll:true});
  source.querySelector('[data-market-info]').setAttribute('aria-expanded','true');
 }
 grid.addEventListener('click',event=>{
  const info=event.target.closest('[data-market-info]');
  if(info){
   const same=activeInfo===info.dataset.marketInfo;
   grid.querySelectorAll('[data-market-info]').forEach(b=>b.setAttribute('aria-expanded','false'));
   activeInfo=same?null:info.dataset.marketInfo;infoTarget=null;
   if(activeInfo)renderInfo();else grid.querySelector('.mobile-evidence-row')?.remove();
  }
  if(event.target.closest('[data-evidence-close]')){
   const focus=grid.querySelector(`[data-market-info="${CSS.escape(activeInfo||'')}"]`);activeInfo=null;grid.querySelector('.mobile-evidence-row')?.remove();focus?.setAttribute('aria-expanded','false');focus?.focus({preventScroll:true});
  }
 });
 grid.addEventListener('change',event=>{if(event.target.matches('[data-evidence-target]')){infoTarget=event.target.value;renderInfo();grid.querySelector('[data-evidence-target]')?.focus({preventScroll:true});}});
 function updateWidth(){grid.style.setProperty('--market-visible-width',grid.clientWidth+'px');}
 new ResizeObserver(updateWidth).observe(grid);
 // Put the original controls back in their original positions at desktop widths.
 function responsive(){
  document.body.classList.toggle('compact-betting',mobileBetting.matches);
  if(mobileBetting.matches){
   toolbar.append(document.querySelector('.sportsbook-control'),document.querySelector('.points-actions'),$('live-game'));
   $('live-game').querySelector('.live-game-details').append($('matchup-rosters'));
   tools.append(controls);sync();
  }else{
   grid.querySelector('.mobile-evidence-row')?.remove();activeInfo=null;
   for(const el of origin.keys())restore(el);
   $('points-results').setAttribute('role','tabpanel');$('points-results').removeAttribute('aria-label');$('points-results').setAttribute('aria-labelledby','prop-tab-'+config.getState().prop);
  }
  config.onResponsive?.();
 }
 mobileBetting.addEventListener('change',responsive);responsive();
 return {sync,restoreFromHistory(){open=Object.hasOwn(history.state||{},'courtsideMarket')?history.state.courtsideMarket:config.getState().prop;sync();}};
}
export function setupMobileSuggestions(){
 const filters=document.querySelector('.points-suggestion-filters'),scan=$('points-scan-summary'),note=$('points-ranking-note'),list=$('points-candidates');
 const markers=new Map();for(const el of [filters,scan,note]){const marker=document.createComment('suggestion desktop position');el.before(marker);markers.set(el,marker);}
 const panel=document.createElement('details');panel.className='mobile-suggestion-options';panel.innerHTML='<summary id="mobile-suggestion-filter-label">Recommendation filters</summary>';
 const methodology=document.createElement('details');methodology.className='mobile-suggestion-method';methodology.innerHTML='<summary>How suggestions are ranked</summary>';
 document.querySelector('.points-signals>.signals-heading').after(panel);
 const more=document.createElement('button');more.type='button';more.className='mobile-suggestion-more';list.after(more);
 more.addEventListener('click',()=>{list.dataset.showAll=String(list.dataset.showAll!=='true');sync();});
 function sync(){
  if(!mobileBetting.matches)return;
  const scope=$('points-scope').selectedOptions[0]?.label||'Selected stat';
  const hit=$('points-hit-filter').value,odds=$('points-price-filter').selectedOptions[0]?.textContent||'Any odds';
  $('mobile-suggestion-filter-label').textContent=`${scope} · ${hit==='0'?'Any hit':hit+'%+ hit'} · ${odds}`;
  const count=list.querySelectorAll('.point-candidate').length;more.hidden=count<=2;
  more.textContent=list.dataset.showAll==='true'?'Show top three suggestions':`Show all ${count} suggestions`;
  more.setAttribute('aria-expanded',String(list.dataset.showAll==='true'));
 }
 function responsive(){
  if(mobileBetting.matches){panel.append(filters,methodology);methodology.append(scan,note);}
  else for(const [el,marker]of markers)marker.after(el);
  sync();
 }
 mobileBetting.addEventListener('change',responsive);responsive();
 return {sync};
}
