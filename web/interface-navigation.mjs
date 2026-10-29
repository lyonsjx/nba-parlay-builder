// Shared navigation and accessibility only; domain data and actions keep their owners.
export function researchSection(heading,path){
 const text=String(heading).toLowerCase();
 if(path==='/backtest.html'){
  if(text.includes('where'))return ['slices','By stat & sample'];
  if(text.includes('calibration'))return ['calibration','Calibration'];
  if(text.includes('uncertainty'))return ['uncertainty','Uncertainty'];
  if(text.includes('method'))return ['method','Method & inputs'];
  return ['results','Held-out results'];
 }
 if(text==='automatic collection')return ['overview','Overview'];
 if(/automat/.test(text))return ['collection','Automation'];
 if(/calibration/.test(text))return ['calibration','Calibration'];
 if(/coverage|data quality/.test(text))return ['coverage','Coverage & quality'];
 if(/receipts/.test(text))return ['archive','Archive'];
 if(/comparison|challenger|pilot|a\/b/.test(text))return ['models','Model comparisons'];
 return ['overview','Overview'];
}
function setupResearchSections(main){
 if(!['/shadow-validation.html','/backtest.html'].includes(location.pathname))return;
 const sections=[...main.querySelectorAll('section')].filter(s=>s.querySelector('h2')&&!s.classList.contains('outcome'));
 if(!sections.length)return;
 const nav=document.createElement('nav');nav.className='md-tabs ui-report-tabs';nav.setAttribute('role','tablist');nav.setAttribute('aria-label','Report sections');
 const workspace=document.createElement('div');workspace.className='ui-report-workspace';sections[0].before(nav,workspace);
 const groups=new Map();
 for(const section of sections){
  const[key,label]=researchSection(section.querySelector('h2').textContent,location.pathname);
  if(!groups.has(key)){
   const panel=document.createElement('div');panel.id='ui-report-'+key;panel.setAttribute('role','tabpanel');panel.setAttribute('aria-labelledby','ui-report-tab-'+key);panel.hidden=true;panel.tabIndex=0;workspace.append(panel);
   const button=document.createElement('button');button.type='button';button.id='ui-report-tab-'+key;button.textContent=label;button.dataset.reportSection=key;button.setAttribute('role','tab');button.setAttribute('aria-controls',panel.id);nav.append(button);groups.set(key,{panel,button});
  }
  groups.get(key).panel.append(section);
 }
 main.querySelectorAll('.two-col').forEach(n=>{if(!n.children.length)n.remove();});
 function activate(key,persist=false){
  if(!groups.has(key))key=groups.keys().next().value;
  for(const[id,{panel,button}]of groups){const on=id===key;panel.hidden=!on;button.setAttribute('aria-selected',String(on));button.tabIndex=on?0:-1;}
  if(persist){const url=new URL(location.href);url.searchParams.set('section',key);history.replaceState(history.state,'',url);}
 }
 const revealAnchor=()=>{let id;try{id=decodeURIComponent(location.hash.slice(1));}catch{return;}if(!id)return;const node=document.getElementById(id),group=[...groups].find(([,g])=>g.panel.contains(node));if(group){activate(group[0]);requestAnimationFrame(()=>node.scrollIntoView({block:'start'}));}};
 activate(new URLSearchParams(location.search).get('section'));revealAnchor();window.addEventListener('hashchange',revealAnchor);
 nav.addEventListener('click',e=>{const key=e.target.closest('[data-report-section]')?.dataset.reportSection;if(key)activate(key,true);});
 nav.addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;e.preventDefault();const all=[...nav.children],i=all.indexOf(document.activeElement),next=e.key==='Home'?0:e.key==='End'?all.length-1:(i+(e.key==='ArrowRight'?1:-1)+all.length)%all.length;activate(all[next].dataset.reportSection,true);all[next].focus();});
 window.addEventListener('popstate',()=>activate(new URLSearchParams(location.search).get('section')));
}
// Keep the owning select and its change contract; offer stat choices as chips.
function statChoices(){
 for(const select of document.querySelectorAll('#points-scope,#gl-add-metric,#gl-metric,#pr-stat,.pg-leg-controls select[data-edit="metric"]')){
  let group=select.nextElementSibling;
  if(!group?.classList.contains('ui-stat-chips')){
   const label=select.closest('label')?.cloneNode(true);label?.querySelectorAll('select').forEach(n=>n.remove());
   group=document.createElement('div');group.className='ui-stat-chips';group.setAttribute('role','radiogroup');group.setAttribute('aria-label',label?.textContent.trim()||select.getAttribute('aria-label')||'Statistic');
   if(select.id)group.id=select.id+'-chips';select.hidden=true;select.after(group);
   const update=()=>{for(const button of group.children){const on=button.dataset.stat===select.value;button.setAttribute('aria-checked',String(on));button.tabIndex=on?0:-1;button.disabled=select.disabled||select.querySelector('option[value="'+CSS.escape(button.dataset.stat)+'"]')?.disabled;}};
   const choose=button=>{if(!button||button.disabled)return;select.value=button.dataset.stat;select.dispatchEvent(new Event('change',{bubbles:true}));update();if(!select.isConnected){const index=select.dataset.index;queueMicrotask(()=>{statChoices();const next=document.querySelector('.pg-leg-controls select[data-edit="metric"][data-index="'+CSS.escape(index||'')+'"]');next?.nextElementSibling?.querySelector('[aria-checked="true"]')?.focus();});}};
   group.addEventListener('click',e=>{const button=e.target.closest('[data-stat]');if(button){e.preventDefault();choose(button);}});
   group.addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End'].includes(e.key))return;e.preventDefault();const buttons=[...group.children].filter(b=>!b.disabled),i=buttons.indexOf(document.activeElement);if(!buttons.length)return;const n=e.key==='Home'?0:e.key==='End'?buttons.length-1:(i+(['ArrowRight','ArrowDown'].includes(e.key)?1:-1)+buttons.length)%buttons.length;choose(buttons[n]);buttons[n].focus();});
   select.addEventListener('change',update);group.updateChoice=update;
  }
  const signature=JSON.stringify([...select.options].map(o=>[o.value,o.text,o.disabled]));
  if(group.dataset.options!==signature){group.replaceChildren(...[...select.options].map(o=>{const b=document.createElement('button');b.type='button';b.dataset.stat=o.value;b.setAttribute('role','radio');b.textContent=({FG3M:'Threes',PRA:'PRA',PR:'PTS + REB',PA:'PTS + AST',RA:'REB + AST'})[o.value]||o.text;b.setAttribute('aria-label',o.text);return b;}));group.dataset.options=signature;}
  group.updateChoice();
 }
}
export function setupInterfaceNavigation(){
 const main=document.querySelector('main');if(!main||document.querySelector('.ui-skip-link'))return;
 main.id||='courtside-main';const skip=document.createElement('a');skip.className='ui-skip-link';skip.href='#'+main.id;skip.textContent='Skip to content';document.body.prepend(skip);
 skip.addEventListener('click',e=>{e.preventDefault();main.tabIndex=-1;main.focus({preventScroll:true});main.scrollIntoView({block:'start'});});
 setupResearchSections(main);
 const menus='.md-secondary>details,.md-market-tools,.ins-nav-menu,#courtside-data-quality';
 document.addEventListener('click',e=>document.querySelectorAll(menus).forEach(d=>{if(d.open&&!d.contains(e.target))d.open=false;}));
 document.addEventListener('keydown',e=>{if(e.key!=='Escape'||document.querySelector('dialog[open]'))return;const open=[...document.querySelectorAll(menus)].filter(d=>d.open);if(open.length){e.preventDefault();open.forEach(d=>d.open=false);open.at(-1).querySelector('summary')?.focus({preventScroll:true});}});
 let frame=0;
 function review(){frame=0;statChoices();
  for(const dialog of document.querySelectorAll('dialog')){
   const heading=dialog.querySelector('h1,h2,h3');if(heading&&!dialog.hasAttribute('aria-label')&&!dialog.hasAttribute('aria-labelledby')){heading.id||=(dialog.id||'courtside-dialog')+'-title';dialog.setAttribute('aria-labelledby',heading.id);}
  }
  for(const box of main.querySelectorAll('.scroll,.pricing-scroll,.ttm-scroll,.pe-scroll,.table-scroll')){
   if(!box.querySelector('table'))continue;
   const overflow=box.clientWidth>0&&box.scrollWidth>box.clientWidth+1;
   if(overflow&&!box.hasAttribute('tabindex')){box.tabIndex=0;box.dataset.uiScrollFocus='true';if(!box.hasAttribute('aria-label')){const title=box.closest('section,article,details')?.querySelector('h2,h3,summary')?.textContent.trim();box.setAttribute('aria-label',(title||'Data')+' table, scroll horizontally');box.dataset.uiScrollLabel='true';}}
   if(!overflow&&box.dataset.uiScrollFocus){box.removeAttribute('tabindex');delete box.dataset.uiScrollFocus;if(box.dataset.uiScrollLabel){box.removeAttribute('aria-label');delete box.dataset.uiScrollLabel;}}
  }
 }
 const schedule=()=>{if(!frame)frame=requestAnimationFrame(review);};
 new MutationObserver(schedule).observe(document.body,{childList:true,subtree:true,characterData:true});window.addEventListener('resize',schedule);document.addEventListener('toggle',schedule,true);document.addEventListener('click',schedule);document.addEventListener('keydown',schedule);schedule();
}
