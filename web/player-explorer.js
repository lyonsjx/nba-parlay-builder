import {requestJSON} from './workflow-client.mjs';
import {readContext} from './workspace-context.mjs';
import {displayPriceState,returnURL} from './player-explorer.mjs';
import {esc} from './sports-identity.mjs';
import {profileHTML,comparisonHTML,initialSelection,selectedMarket,availableAction,selectionLabel} from './player-research-view.mjs';
const $=id=>document.getElementById(id),query=new URLSearchParams(location.search),saved=readContext().value;
const embedded=window.parent!==window&&query.get('embedded')==='1';
const canEdit=embedded&&query.get('slipActions')==='1';
const game=query.get('game')||saved.game||'',book=(query.get('book')||saved.book)==='bet365'?'bet365':'fanduel';
// A saved global player is not an implicit selection for a different matchup.
let ids=[query.get('player'),query.get('compare')].filter(x=>/^\d{1,8}$/.test(x||''));ids=[...new Set(ids)].slice(0,2);
let selections=[initialSelection(null,query.get('metric')||saved.prop,query.get('target')),initialSelection(null,query.get('compareMetric')||query.get('metric'),query.get('compareTarget'))];
let data=null,options=[],generation=0,controller=null,pickerIndex=0,samples=['current','current'],pending=null,refreshTimer=null,replacementDone=false;
const added=new Set();
const replacement=query.get('replace')||'',fromSlip=query.get('from')==='slip',originalSelection={...selections[0]};
const back=returnURL(query.get('return')||'/?'+new URLSearchParams({game,book,view:'builder'})+(fromSlip?'#slip':''));
$('pe-return').href=back;$('pe-return').textContent=fromSlip?'← Back to My Slip':'← Back to odds';
if(embedded){document.body.classList.add('pe-embedded');try{document.documentElement.dataset.theme=localStorage.getItem('courtside-theme')==='light'?'light':'dark';}catch{}}
function notify(type,extra={}){if(embedded)window.parent.postMessage({type,...extra},location.origin);}
function message(text){$('pe-status').textContent=text;}
function syncURL(){const q=new URLSearchParams(location.search);for(const [key,val]of Object.entries({player:ids[0],compare:ids[1],metric:selections[0].metric,target:selections[0].target,compareMetric:selections[1].metric,compareTarget:selections[1].target,game,book})){if(val==null||val==='')q.delete(key);else q.set(key,String(val));}history.replaceState(history.state,'','?'+q);}
function render(){
 if(!data)return;
 const focus=document.activeElement,focusInfo=focus?.closest('[data-research-index]')?{index:focus.closest('[data-research-index]').dataset.researchIndex,key:['researchStat','researchTarget','researchSample'].find(k=>focus.dataset[k]!=null),value:null}:null;
 if(focusInfo?.key)focusInfo.value=focus.dataset[focusInfo.key];
 const profiles=ids.map(id=>data.profiles.find(p=>String(p.id)===id)).filter(Boolean);
 $('pe-title').textContent=profiles.length===2?'Compare legs':profiles[0]?.name||'Find a player';
 const g=data.game,matchup=g?g.away.abbreviation+' @ '+g.home.abbreviation:game?'Matchup unavailable':'Player history';
 $('pe-matchup').textContent=matchup+' · '+(book==='bet365'?'bet365':'FanDuel');
 notify('courtside-research-context',{title:matchup,from:fromSlip?'slip':'odds'});
 $('pe-profiles').classList.toggle('research-pair',profiles.length===2);
 $('pe-profiles').innerHTML=profiles.map((p,i)=>profileHTML(p,selections[i],data,{index:i,sample:samples[i],compact:profiles.length===2,locked:!!replacement&&i===0&&profiles.length===2})).join('');
 $('pe-comparison').hidden=profiles.length!==2;$('pe-comparison').innerHTML=comparisonHTML(profiles,selections,data);$('pe-profiles').after($('pe-comparison'));
 if(profiles.length===2)$('pe-comparison').insertAdjacentHTML('beforeend','<button type="button" id="pe-remove-comparison">Remove comparison</button>');
 $('pe-actions').hidden=!profiles.length;$('pe-advanced').hidden=!profiles.length;
 $('pe-compare').textContent=profiles.length===2?'Change replacement':'Compare replacement';
 $('pe-source-details').innerHTML=profiles.map(p=>`<h3>${esc(p.name)}</h3>${(p.historyWarnings||[]).map(w=>`<p>${esc(w)}</p>`).join('')}${(p.historySources||[]).map(s=>`<p>${esc(s.season)} · ${s.available?'NBA history':'Unavailable'} · ${esc(s.fetchedAt||'No source timestamp')}${s.stale?' · saved / stale':''}</p>`).join('')}`).join('');
 $('pe-advanced-content').replaceChildren();
 document.querySelectorAll('#pe-profiles button,#pe-comparison button,#pe-compare,#pe-find,#pe-picker button,#pe-search').forEach(el=>el.disabled=!!pending);
 if(replacement&&profiles.length===2)document.querySelectorAll('[data-research-index="0"] [data-research-stat],[data-research-index="0"] [data-research-target]').forEach(el=>el.disabled=true);
 const i=profiles.length-1,p=profiles[i],row=selectedMarket(p,selections[i]),reason=availableAction(row,p,g);
 const same=replacement&&row?.id===replacement;
 $('pe-add').disabled=!!reason||!!pending||same||replacementDone||added.has(row?.id);
 $('pe-compare').disabled=!!pending||replacementDone;$('pe-find').disabled=!!pending||replacementDone;
 $('pe-add').textContent=replacementDone?'Replaced in My Slip':added.has(row?.id)?'Added to My Slip':pending?'Checking current offer…':!canEdit?'Review this leg in odds':replacement?`Replace with ${p.name.split(' ').at(-1)} ${selectionLabel(selections[i])}`:`Add ${selectionLabel(selections[i])} to My Slip`;
 $('pe-action-status').textContent=replacementDone?'Replacement saved. Return to My Slip to review your ticket.':reason||(same?'Choose another milestone or compare a replacement.':replacement?`Replacing ${selectionLabel(originalSelection)}. Your slip changes only when you select Replace.`:'An individual offer is not a complete parlay quote.');
 if(focusInfo?.key){const attr=focusInfo.key.replace(/[A-Z]/g,c=>'-'+c.toLowerCase());document.querySelector(`[data-research-index="${focusInfo.index}"] [data-${attr}="${CSS.escape(focusInfo.value)}"]`)?.focus({preventScroll:true});}
 syncURL();
}
async function load(){
 if(!ids.length)return;
 const turn=++generation;controller?.abort();controller=new AbortController();const requestController=controller,timeout=setTimeout(()=>requestController.abort(),18000);
 message('Loading player history and observed prices…');$('pe-add').disabled=true;
 try{
  const next=await requestJSON('/api/player-explorer?'+new URLSearchParams({players:ids.join(','),game,book}),{signal:controller.signal,timeoutMs:15000});
  if(turn!==generation)return;
  if(next.gameId!==game||next.book!==book||!ids.every(id=>next.profiles?.some(p=>String(p.id)===id)))throw Error('The response does not match the selected players and market.');
  data=next;options=(game?next.options:next.directory)||[];render();
  message(next.gameWarning||'');notify('courtside-research-ready',{status:'ready'});
  if(query.get('mode')==='compare'&&ids.length===1){query.delete('mode');openPicker(1);}
 }catch(error){if(turn!==generation)return;message('Research could not load. Your slip is unchanged.');$('pe-profiles').innerHTML=`<div class="research-empty"><p>${esc(error.message)}</p><button type="button" data-research-retry>Retry player research</button></div>`;$('pe-actions').hidden=true;$('pe-comparison').hidden=true;notify('courtside-research-ready',{status:'failed'});}
 finally{clearTimeout(timeout);}
}
function renderPicker(){const term=$('pe-search').value.toLowerCase().trim(),rows=options.filter(p=>!(pickerIndex===1&&String(p.id)===ids[0])&&`${p.name||p.full_name} ${p.team||''}`.toLowerCase().includes(term)).slice(0,40);$('pe-search-results').innerHTML=rows.length?rows.map(p=>`<button type="button" data-research-player="${esc(p.id)}"><strong>${esc(p.name||p.full_name)}</strong><span>${esc(p.team||'NBA player')}</span></button>`).join(''):'<p>No matching players. Try another name.</p>';}
function openPicker(index){if(pending)return;pickerIndex=fromSlip?1:index;$('pe-picker').hidden=false;$('pe-picker-title').textContent=pickerIndex?'Compare a replacement':'Choose a player';$('pe-search').value='';renderPicker();$('pe-search').focus();}
function closePicker(){$('pe-picker').hidden=true;(pickerIndex?$('pe-compare'):$('pe-find')).focus({preventScroll:true});}
async function directory(){message('Loading players…');try{if(game){const r=await requestJSON('/api/game-roster?'+new URLSearchParams({game}),{timeoutMs:12000});options=(r.teams||[]).flatMap(t=>(t.players||[]).map(p=>({id:String(p.id),name:p.name||p.full_name,team:t.team?.abbreviation})));}else{const r=await requestJSON('/api/players',{timeoutMs:12000});options=r.players||[];}message(game?'Choose a player from this matchup.':'Choose a player to research.');openPicker(0);notify('courtside-research-ready',{status:'ready'});}catch{message('Player search is unavailable. Return to odds and open a player there.');$('pe-profiles').innerHTML='<button type="button" data-directory-retry>Retry player search</button>';notify('courtside-research-ready',{status:'failed'});}}
$('pe-find').onclick=()=>openPicker(0);$('pe-compare').onclick=()=>openPicker(1);$('pe-picker-close').onclick=closePicker;$('pe-search').oninput=renderPicker;
document.addEventListener('click',event=>{
 if(pending)return;
 const selected=event.target.closest('[data-research-player]');if(selected){if(!options.some(p=>String(p.id)===selected.dataset.researchPlayer))return;ids[pickerIndex]=selected.dataset.researchPlayer;if(pickerIndex===0){ids=ids.slice(0,1);selections[0]={...selections[0],target:null};}else {if(replacement)selections[0]={...originalSelection};selections[1]={metric:selections[0].metric,target:null};}closePicker();void load();return;}
 const article=event.target.closest('[data-research-index]'),index=Number(article?.dataset.researchIndex),button=event.target.closest('button');
 if(article&&button){if(button.dataset.researchStat){selections[index]={metric:button.dataset.researchStat,target:null};render();}if(button.dataset.researchTarget){selections[index].target=Number(button.dataset.researchTarget);render();}if(button.dataset.researchSample){samples[index]=button.dataset.researchSample;render();}}
 if(event.target.closest('#pe-remove-comparison')){ids=ids.slice(0,1);render();$('pe-compare').focus();}
 if(event.target.closest('[data-research-retry]'))void load();if(event.target.closest('[data-directory-retry]'))void directory();
});
$('pe-add').onclick=()=>{
 const i=ids.length-1,p=data?.profiles.find(p=>String(p.id)===ids[i]),row=selectedMarket(p,selections[i]);if(availableAction(row,p,data?.game))return;
 if(!canEdit){const url='/?'+new URLSearchParams({game,book,view:'builder',prop:row.metric,marketContract:row.id});if(embedded)notify('courtside-research-market',{url});else location.assign(url);return;}
 if(pending)return;pending=crypto.randomUUID();render();const requestId=pending;
 notify('courtside-research-select',{requestId,id:row.id,metric:row.metric,american:row.american,decimal:row.decimal});
 clearTimeout(refreshTimer);refreshTimer=setTimeout(()=>{if(pending===requestId){pending=null;render();$('pe-action-status').textContent='No confirmation received. Return to My Slip to check before retrying.';}},20000);
};
window.addEventListener('message',event=>{if(event.origin!==location.origin||event.source!==window.parent||event.data?.type!=='courtside-research-selected'||event.data.requestId!==pending)return;if(event.data.ok){replacementDone=!!replacement;const p=data?.profiles.find(p=>String(p.id)===ids.at(-1)),row=selectedMarket(p,selections[ids.length-1]);if(row)added.add(row.id);}pending=null;clearTimeout(refreshTimer);render();$('pe-action-status').textContent=event.data.ok?event.data.message:event.data.error;if(!event.data.ok){const refresh=document.createElement('button');refresh.type='button';refresh.textContent='Refresh research';refresh.onclick=()=>load();$('pe-action-status').append(' ',refresh);}});
$('pe-heatmaps-open').onclick=async()=>{if(!data)return;$('pe-heatmaps-open').disabled=true;try{const [{mountHeatmaps},{mountTiming}]=await Promise.all([import('./milestone-heatmaps.js'),import('./milestone-timing.js')]);for(const href of ['/milestone-heatmaps.css','/milestone-timing.css'])if(!document.querySelector(`link[href="${href}"]`)){const l=document.createElement('link');l.rel='stylesheet';l.href=href;document.head.append(l);}const root=$('pe-advanced-content');root.innerHTML=data.profiles.filter(p=>ids.includes(String(p.id))).map(p=>`<article class="pe-profile" data-player-id="${esc(p.id)}"><h3>${esc(p.name)}</h3></article>`).join('');mountHeatmaps(root,data,{metric:selections[0].metric,venue:'all'});mountTiming(root,data,{metric:selections[0].metric});}catch{message('Advanced research could not load. The game log remains available.');}finally{$('pe-heatmaps-open').disabled=false;}};
document.addEventListener('keydown',event=>{if(event.key==='Escape'){if(!$('pe-picker').hidden){event.preventDefault();closePicker();}else if(embedded){event.preventDefault();notify('courtside-research-close');}}});
if(ids.length)void load();else void directory();
// Age the existing observation without issuing a feed refresh or replacing the active selection.
setInterval(()=>{if(!document.hidden&&data){for(const article of document.querySelectorAll('[data-research-index]')){const n=Number(article.dataset.researchIndex),p=data.profiles.find(p=>String(p.id)===ids[n]),row=selectedMarket(p,selections[n]),age=Math.max(0,Math.floor((Date.now()-Date.parse(row?.priceAt))/60000)),label=article.querySelector('.research-price-age');if(row&&label){label.textContent=(book==='bet365'?'bet365':'FanDuel')+' · '+(displayPriceState(row,data.game)!=='current'?'Saved / unavailable price · reference only':`Price checked ${age===0?'less than a minute ago':age+' min ago'}`);}}const i=ids.length-1,p=data.profiles.find(p=>String(p.id)===ids[i]),reason=availableAction(selectedMarket(p,selections[i]),p,data.game);if(reason){$('pe-add').disabled=true;$('pe-action-status').textContent=reason;}}},15000);
