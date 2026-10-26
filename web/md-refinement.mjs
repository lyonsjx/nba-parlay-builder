// Presentation helpers only. Never infer price freshness, eligibility or cash outcomes.
export function marketStatusSummary(message){
 const text=String(message||'').trim();
 if(!text)return '';
 if(/saved/i.test(text)&&/could not|failed|unavailable|no priced/i.test(text))return 'Odds unavailable · Showing saved prices';
 if(/after tip-off|saved.*prices|saved price references|showing saved/i.test(text))return 'Saved prices · Check the sportsbook before using';
 if(/could not|failed|unavailable|error/i.test(text))return 'Market data unavailable · Details';
 if(/choose.*matchup|select.*matchup/i.test(text))return 'Choose a matchup to view player milestones';
 if(/loading|connecting|checking/i.test(text))return 'Loading player milestones…';
 return text.length>115?'Market status · Details':text;
}
export function boostStatusSummary(message){
 const text=String(message||'').trim();
 if(/no upcoming games remain/i.test(text))return 'Boost picks closed · No upcoming games';
 if(/failed|unavailable|error/i.test(text))return 'Boost picks unavailable · Details';
 if(/loading|checking|updating|refreshing/i.test(text))return 'Boost picks updating · Details';
 return 'Slate boost status · Details';
}
// Display the existing classification in words; never recalculate eligibility.
export function marketEvidenceLabel(status){
 const labels={'Review':'Review estimate','Insufficient history':'Limited history','Model unavailable':'No estimate'};
 return labels[status]||String(status||'Unrated');
}
function refineMobileMarketContext(){
 const panel=document.querySelector('.points-panel'),toolbar=document.querySelector('.mobile-builder-toolbar');
 if(!panel||!toolbar)return;
 const phone=matchMedia('(max-width:767px)'),origins=new Map();
 const checks=document.createElement('details');checks.className='md-mobile-checks';checks.hidden=true;
 checks.innerHTML='<summary><span>Data checks</span><span class="md-mobile-checks-status"></span></summary><div class="md-mobile-checks-content"></div>';
 toolbar.after(checks);const content=checks.lastElementChild,label=checks.querySelector('.md-mobile-checks-status');
 const sync=()=>{
  const boost=document.getElementById('boost-slate-status')?.closest('.md-status');
  const nodes=[document.getElementById('live-game'),document.getElementById('points-coverage'),boost].filter(Boolean);
  if(phone.matches){
   for(const node of nodes){if(!origins.has(node)){const marker=document.createComment('mobile data checks origin');node.before(marker);origins.set(node,marker);}if(node.parentElement!==content)content.append(node);}
   const hidden=!nodes.some(n=>!n.hidden);if(checks.hidden!==hidden)checks.hidden=hidden;
   const phase=document.getElementById('live-phase')?.textContent||'',coverage=document.getElementById('points-coverage');
   const failed=/unavailable|failed|error/i.test(phase+' '+(boost?.textContent||''));
   const saved=/saved|stale/i.test(phase+' '+(document.getElementById('live-check')?.textContent||''));
   const coverageState=coverage&&!coverage.hidden?coverage.dataset.status:null;
   const text=[failed?'Some sources unavailable':saved?'Saved data':phase||'Checking sources',coverageState?'Coverage '+coverageState:''].filter(Boolean).join(' · ');
   if(label.textContent!==text)label.textContent=text;
   checks.classList.toggle('has-warning',failed||saved||coverageState==='unknown'||coverageState==='incomplete');
  }else{
   for(const[node,marker]of origins)if(marker.isConnected&&node.parentElement===content)marker.after(node);
   if(!checks.hidden)checks.hidden=true;
  }
 };
 new MutationObserver(sync).observe(panel,{childList:true,subtree:true,characterData:true,attributes:true,attributeFilter:['hidden','data-status','aria-selected']});
 const schedule=document.querySelector('.tonight-section');if(schedule)new MutationObserver(sync).observe(schedule,{childList:true,subtree:true,characterData:true});
 phone.addEventListener('change',sync);
 document.addEventListener('courtside:panelchange',e=>{if(phone.matches&&e.detail?.panel==='matchup')checks.open=true;});
 sync();
}
// Existing nodes are moved, not cloned: IDs, listeners, draft values and controllers survive.
export function statusDisclosure(node,summaryFor){
 if(!node||node.closest('.md-status'))return;
 const wrapper=document.createElement('details');wrapper.className='md-status';
 const summary=document.createElement('summary'),label=document.createElement('span'),more=document.createElement('span');more.textContent='Details';more.className='md-status-more';summary.append(label,more);node.before(wrapper);wrapper.append(summary,node);
 const update=()=>{const text=node.textContent.trim();label.textContent=summaryFor(text);wrapper.hidden=node.hidden||!text;};
 new MutationObserver(update).observe(node,{childList:true,subtree:true,characterData:true,attributes:true,attributeFilter:['hidden']});update();return wrapper;
}
export function refineSlip(slip){
 if(!slip)return;
 const $=id=>document.getElementById(id),footer=slip.querySelector('.ticket-footer');
 const advanced=document.createElement('details');advanced.className='md-slip-options';advanced.innerHTML='<summary>Ticket preferences &amp; quote</summary><div class="md-slip-options-body"></div>';
 const body=advanced.lastElementChild,stake=$('ticket-stake').closest('label'),inputs=stake.parentElement;
 // Stake stays primary once populated. All remaining settings are progressively disclosed.
 for(const node of [...footer.children]){
  if(node===inputs){footer.insertBefore(stake,inputs);body.append(inputs);}
  else if(node.matches('.ticket-field,#ticket-boost-help,.ticket-goal-options,#ticket-goal-progress,.ticket-quote-options'))body.append(node);
 }
 footer.prepend(advanced);advanced.after(stake);
 const note=document.createElement('p');note.className='md-slip-empty-note';note.textContent='No selections yet';
 const hint=document.createElement('p');hint.className='md-slip-empty-hint';hint.textContent='Choose a player milestone to start your ticket.';
 const browse=document.createElement('button');browse.type='button';browse.className='md-button';browse.textContent='Browse player milestones';browse.onclick=()=>{window.courtsideShell?.closeSlip();window.courtsideShell?.activatePanel('props');document.querySelector('#points-categories button.active')?.focus({preventScroll:true});};
 const empty=document.createElement('div');empty.className='md-slip-empty';empty.append(note,hint,browse);$('points-slip-legs').before(empty);
 const logLink=$('bet-log-open');advanced.after(logLink);
 const update=()=>{const n=Number($('points-slip-count').textContent)||0;slip.dataset.empty=String(!n);empty.hidden=!!n;$('points-slip-clear').disabled=!n;slip.querySelector('.slip-price-controls').hidden=!n;stake.hidden=false;if(n){if(stake.parentElement!==footer)advanced.after(stake);}else if(stake.parentElement!==body)body.prepend(stake);logLink.classList.toggle('md-empty-log',!n);};
 new MutationObserver(update).observe($('points-slip-count'),{childList:true,subtree:true,characterData:true});update();
}
export function refineWorkspace(){
 const $=id=>document.getElementById(id);
 refineSlip(document.querySelector('.points-slip'));
 statusDisclosure($('points-alert'),marketStatusSummary);
 // Boost module mounts after shell setup. Observe only the small schedule section.
 for(const [selector,label] of [['#portfolio-risk','Portfolio risk & exposure'],['#rotation-monitor','Roles & rotation monitoring']]){const node=document.querySelector(selector);if(node){const fold=document.createElement('details');fold.className='md-refinement-fold';const title=document.createElement('summary');title.textContent=label;node.before(fold);fold.append(title,node);}}
 const lab=$('automatic-lab');if(lab)new MutationObserver(()=>{const progress=$('auto-progress'),empty=lab.querySelector('.auto-empty,.ux-state');if(progress)progress.hidden=!!empty;}).observe(lab,{childList:true,subtree:true,characterData:true});
 const schedule=document.querySelector('.tonight-section');
 const boosts=()=>{const node=$('boost-slate-status');if(node&&!node.closest('.md-status'))statusDisclosure(node,boostStatusSummary);};
 boosts();if(schedule)new MutationObserver(boosts).observe(schedule,{childList:true});
 refineMobileMarketContext();

}
