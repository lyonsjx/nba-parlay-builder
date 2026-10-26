import {readContext,rememberContext} from './workspace-context.mjs';
// Presentation only: existing Explorer services own cohorts, estimates and markets.
const tabs=[['overview','Overview'],['splits','Splits'],['matchup','Matchup'],['props','Props'],['timing','Timing']];
let selected=new URLSearchParams(location.search).get('panel')==='heatmap'?'props':readContext().value.playerTab||'overview';
export function showPlayerTab(key){
 selected=tabs.some(t=>t[0]===key)?key:'overview';rememberContext({playerTab:selected});document.body.dataset.playerTab=selected;document.getElementById('pe-profiles')?.setAttribute('aria-labelledby','md-player-'+selected);
 document.querySelectorAll('#md-player-tabs button').forEach(b=>{const on=b.dataset.playerTab===selected;b.setAttribute('aria-selected',String(on));b.tabIndex=on?0:-1;});
 document.querySelectorAll('.pe-profile>[data-research-group]').forEach(n=>{if(n.dataset.researchGroup==='identity')return;const on=n.dataset.researchGroup===selected;n.hidden=!on;if(on&&n.matches('details'))n.open=true;});
}
export function mountPlayerView(root){
 if(!root)return;
 if(!document.getElementById('md-player-options')){
  const options=document.createElement('details');options.id='md-player-options';options.className='md-player-options';options.innerHTML='<summary>Sample, threshold &amp; heatmaps</summary>';
  const toolbar=document.querySelector('.pe-toolbar');toolbar.append(options);
  for(const n of [document.querySelector('.pe-filters'),document.getElementById('pe-heatmaps-open'),document.getElementById('pe-definition')])if(n)options.append(n);
 }

 let nav=document.getElementById('md-player-tabs');
 if(!nav){nav=document.createElement('nav');nav.id='md-player-tabs';nav.className='md-tabs';nav.setAttribute('role','tablist');nav.setAttribute('aria-label','Player research sections');nav.innerHTML=tabs.map(([key,label])=>`<button type="button" role="tab" id="md-player-${key}" data-player-tab="${key}" aria-controls="pe-profiles">${label}</button>`).join('');root.before(nav);
  nav.addEventListener('click',e=>{const b=e.target.closest('button');if(b)showPlayerTab(b.dataset.playerTab);});
  nav.addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;e.preventDefault();const all=[...nav.children],i=all.indexOf(document.activeElement),next=e.key==='Home'?0:e.key==='End'?all.length-1:(i+(e.key==='ArrowRight'?1:-1)+all.length)%all.length;all[next].focus();showPlayerTab(all[next].dataset.playerTab);});
  document.getElementById('pe-heatmaps-open')?.addEventListener('click',()=>showPlayerTab('props'),true);
  root.addEventListener('click',e=>{if(e.target.closest('[data-mh-timing]'))showPlayerTab('timing');},true);
 }
 const tagSupplementary=()=>root.querySelectorAll('.pe-profile>.mh-panel,.pe-profile>.ttm-panel').forEach(n=>n.dataset.researchGroup=n.classList.contains('mh-panel')?'props':'timing');
 tagSupplementary();
 if(!root.dataset.mdObserved){root.dataset.mdObserved='true';new MutationObserver(records=>{if(records.some(r=>[...r.addedNodes].some(n=>n.nodeType===1&&n.matches('.mh-panel,.ttm-panel')))){tagSupplementary();showPlayerTab(selected);}}).observe(root,{childList:true,subtree:true});}
 root.setAttribute('role','tabpanel');root.setAttribute('aria-labelledby','md-player-'+selected);showPlayerTab(selected);
}
