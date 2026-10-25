// Presentation only: the mobile sheet contains the original slip and its controls.
import {courtIcon} from './sports-identity.mjs';
const $=id=>document.getElementById(id);
const narrow=matchMedia('(max-width: 900px)');
const sections=[['builder','Tonight','▦'],['lab','Parlays','⌘'],['live','Live','◉'],['slip','My Slip','⌕'],['results','Results','◷'],['intelligence','Intelligence','☷']];
export function setupMobileShell({getState,onNavigate}={}){
 const dashboard=!getState,slip=document.querySelector('.points-slip');
 const shell=document.createElement('div');shell.className='mobile-shell';
 shell.innerHTML=`${slip?'<button type="button" class="mobile-slip-summary" aria-controls="mobile-slip" aria-expanded="false"><span><b id="mobile-leg-count">0 legs</b><small id="mobile-price-kind">Calculated odds</small></span><span><b id="mobile-odds">—</b><small id="mobile-return">Return —</small></span><strong>Open slip ↑</strong></button>':''}<nav class="mobile-nav" aria-label="Main navigation">${sections.map(([id,label,icon])=>`<a href="/" data-mobile-section="${id}"><span aria-hidden="true">${courtIcon(id)}</span><b>${label}</b></a>`).join('')}</nav>`;
 document.body.append(shell);
 let fromReturn=new URLSearchParams(location.search).get('return');
 if(!fromReturn?.startsWith('/')||fromReturn.startsWith('//'))fromReturn='/';
 const returnURL=new URL(fromReturn,location.origin);
 function routeURL(section){
  const url=dashboard?new URL(returnURL):new URL(location.href);
  url.pathname='/';url.searchParams.set('view',section==='research'?'research':'builder');url.hash=section==='lab'?'lab':section==='log'?'bets':'';
  return url.pathname+url.search+url.hash;
 }
 let openingLog=false,lastSection='builder';
 function section(){return dashboard?'intelligence':getState().view==='research'?'research':location.hash==='#lab'?'lab':location.hash==='#bets'?'log':'builder';}
 function syncNavigation(){
  const selected=section();document.body.dataset.mobileSection=selected;
  shell.querySelectorAll('[data-mobile-section]').forEach(a=>{
   const key=a.dataset.mobileSection;
   a.href=key==='live'?'/live-tracker.html':key==='intelligence'?'/model-health.html':key==='results'?'/postgame-diagnostics.html':key==='slip'?'/?view=builder#slip':routeURL(key);
   if(selected===key)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');
  });
  if(!dashboard&&narrow.matches){
   if(selected==='lab')$('parlay-lab').open=true;
   if(selected==='log'&&!$('bet-log-dialog').open&&!openingLog){openingLog=true;queueMicrotask(()=>{if(narrow.matches)$('bet-log-open').click();openingLog=false;});}
  }
 }
 shell.addEventListener('click',event=>{
  const link=event.target.closest('a[data-mobile-section]');if(!link||dashboard||['live','results','intelligence'].includes(link.dataset.mobileSection)||event.metaKey||event.ctrlKey)return;
  if(link.dataset.mobileSection==='slip'){event.preventDefault();shell.querySelector('.mobile-slip-summary')?.click();return;}
  event.preventDefault();const key=link.dataset.mobileSection,old=section(),view=getState().view;
  if(key==='log')lastSection=old==='log'?'builder':old;
  closeSlip();
  // Existing view handlers retain the builder's scroll position and player state.
  onNavigate(key==='research'?'research':'builder');
  const url=new URL(location.href);url.hash=key==='lab'?'lab':key==='log'?'bets':'';
  if(view===getState().view&&old!==key)history.pushState(history.state,'',url);else history.replaceState(history.state,'',url);
  syncNavigation();
  if(key==='lab'){window.scrollTo({top:0,behavior:'instant'});$('parlay-lab').querySelector('summary').focus({preventScroll:true});}
 });
 document.addEventListener('courtside:viewchange',syncNavigation);
 window.addEventListener('popstate',()=>{if(!dashboard&&location.hash!=='#bets'&&$('bet-log-dialog').open)$('bet-log-dialog').close();syncNavigation();});
 window.addEventListener('hashchange',syncNavigation);
 const resize=new ResizeObserver(()=>document.documentElement.style.setProperty('--mobile-shell-height',shell.getBoundingClientRect().height+'px'));resize.observe(shell);
 let returnFocus=null,scrollY=0,wasOpen=false;
 const overlay=document.createElement('div');overlay.className='mobile-slip-backdrop';overlay.hidden=true;
 let close;
 if(slip){
  slip.id='mobile-slip';
  close=document.createElement('button');close.type='button';close.className='mobile-slip-close';close.textContent='×';close.setAttribute('aria-label','Close bet slip');slip.querySelector('.slip-heading').append(close);slip.tabIndex=-1;
  slip.before(overlay);
  function openSlip(){
   if(!narrow.matches||wasOpen)return;
   returnFocus=document.activeElement;scrollY=window.scrollY;wasOpen=true;
   document.body.style.top=-scrollY+'px';document.body.classList.add('mobile-slip-open');
   document.querySelector('.app-content').inert=true;shell.inert=true;
   slip.inert=false;slip.setAttribute('role','dialog');slip.setAttribute('aria-modal','true');slip.removeAttribute('aria-hidden');overlay.hidden=false;
   shell.querySelector('.mobile-slip-summary').setAttribute('aria-expanded','true');close.focus({preventScroll:true});viewport();
  }
  shell.querySelector('.mobile-slip-summary').addEventListener('click',openSlip);
  close.addEventListener('click',closeSlip);overlay.addEventListener('click',closeSlip);
  slip.addEventListener('keydown',event=>{
   if(!wasOpen)return;
   if(event.key==='Escape'){event.preventDefault();event.stopPropagation();closeSlip();}
   if(event.key==='Tab'){
    const items=[...slip.querySelectorAll('button:not(:disabled),input:not(:disabled),select:not(:disabled),summary,a[href]')].filter(el=>el.getClientRects().length);
    const first=items[0],last=items.at(-1);
    if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus();}
    else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus();}
   }
  });
  // A player link or journal dialog leaves the sheet and returns to normal navigation.
  slip.addEventListener('click',event=>{if(event.target.closest('[data-profile], [data-research], #bet-log-open'))closeSlip();},true);
  const dialog=$('bet-log-dialog');dialog.addEventListener('close',()=>{if(location.hash==='#bets'){const url=new URL(location.href);url.hash=lastSection==='lab'?'lab':'';history.replaceState(history.state,'',url);syncNavigation();}});
  new MutationObserver(()=>{if(dialog.open&&wasOpen)closeSlip();}).observe(dialog,{attributes:true,attributeFilter:['open']});
  let queued=false;
  const updateSummary=()=>{
   queued=false;$('mobile-leg-count').textContent=($('points-slip-count').textContent||'0')+($('points-slip-count').textContent==='1'?' leg':' legs');
   $('mobile-odds').textContent=$('points-ticket-price').textContent;
   $('mobile-return').textContent='Return '+$('points-ticket-return').textContent;
   $('mobile-price-kind').textContent=$('points-ticket-price-label').textContent;
  };
  new MutationObserver(()=>{if(!queued){queued=true;requestAnimationFrame(updateSummary);}}).observe(slip,{subtree:true,childList:true,characterData:true});updateSummary();
 }
 function closeSlip(){
  if(!wasOpen)return;wasOpen=false;
  document.body.classList.remove('mobile-slip-open');document.body.style.top='';
  document.querySelector('.app-content').inert=false;shell.inert=false;overlay.hidden=true;
  slip.removeAttribute('role');slip.removeAttribute('aria-modal');shell.querySelector('.mobile-slip-summary').setAttribute('aria-expanded','false');
  slip.inert=narrow.matches;if(narrow.matches)slip.setAttribute('aria-hidden','true');
  window.scrollTo({top:scrollY,behavior:'instant'});if(returnFocus?.isConnected)returnFocus.focus({preventScroll:true});
 }
 function viewport(){
  const vv=window.visualViewport;document.documentElement.style.setProperty('--visible-height',(vv?.height||window.innerHeight)+'px');document.documentElement.style.setProperty('--visible-top',(vv?.offsetTop||0)+'px');
  const active=document.activeElement;
  if(wasOpen&&slip.contains(active)&&active.matches('input,select,textarea'))requestAnimationFrame(()=>active.scrollIntoView({block:'nearest'}));
 }
 window.visualViewport?.addEventListener('resize',viewport,{passive:true});window.visualViewport?.addEventListener('scroll',viewport,{passive:true});
 function responsive(){
  if(!narrow.matches)closeSlip();
  if(slip){slip.inert=narrow.matches&&!wasOpen;if(slip.inert)slip.setAttribute('aria-hidden','true');else slip.removeAttribute('aria-hidden');}
  syncNavigation();viewport();
 }
 narrow.addEventListener('change',responsive);responsive();
 if(location.hash==='#slip'&&slip&&narrow.matches)queueMicrotask(()=>shell.querySelector('.mobile-slip-summary')?.click());
}
if(location.pathname.endsWith('/shadow-validation.html'))setupMobileShell();
