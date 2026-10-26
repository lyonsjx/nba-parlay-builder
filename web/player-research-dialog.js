import {buttonResearchURL} from './player-explorer.mjs';
import {startMeasure} from './performance-client.mjs';
let dialog,frame,trigger,returnScroll=0,closing=false,returning=false,openedURL='',finishOpening=null;
function targetURL(value){try{const u=new URL(value,location.href);return u.origin===location.origin&&u.pathname==='/player-explorer.html'?u:null;}catch{return null;}}
function replaceFrame(url){frame.contentWindow.location.replace(url);}
function ensure(){
 if(dialog)return;
 dialog=document.createElement('dialog');dialog.className='player-context-dialog';dialog.id='player-research-dialog';dialog.setAttribute('aria-labelledby','player-context-title');
 dialog.innerHTML='<header><h2 id="player-context-title">Player research</h2><button type="button" data-player-context-close aria-label="Close player research">× Close</button></header><p role="status" data-context-status>Loading cached player research…</p><iframe title="Player research and milestone heatmaps" sandbox="allow-scripts allow-same-origin allow-forms allow-downloads"></iframe>';
 document.body.append(dialog);frame=dialog.querySelector('iframe');
 dialog.querySelector('[data-player-context-close]').addEventListener('click',()=>dialog.close());
 dialog.addEventListener('close',()=>{
  finishOpening?.('cancelled');finishOpening=null;
  openedURL='';replaceFrame('about:blank');if(!closing){if(history.state?.courtsidePlayerResearch){returning=true;history.back();}else{const u=new URL(location.href);u.searchParams.delete('playerDetail');history.replaceState(history.state,'',u);}}
  closing=false;window.scrollTo({top:returnScroll,behavior:'instant'});if(trigger?.isConnected)trigger.focus({preventScroll:true});
 });
 frame.addEventListener('load',()=>{if(!openedURL)dialog.querySelector('[data-context-status]').textContent='';});
 window.addEventListener('message',event=>{
  if(event.origin!==location.origin||event.source!==frame.contentWindow)return;
  if(event.data?.type==='courtside-research-ready'&&openedURL){finishOpening?.(event.data.status==='failed'?'failed':'ready');finishOpening=null;dialog.querySelector('[data-context-status]').textContent='Historical research · your game, sportsbook and slip remain unchanged.';}
  if(event.data?.type==='courtside-research-close')dialog.close();
  if(event.data?.type==='courtside-research-market'){
   let u;try{u=new URL(event.data.url,location.origin);}catch{return;}if(u.origin!==location.origin||u.pathname!=='/'||!u.searchParams.get('marketContract'))return;
   closing=true;dialog.close();location.assign(u.pathname+u.search+u.hash);
  }
 });
}
export function openPlayerResearch(value,source,{push=true}={}){
 const target=targetURL(value);if(!target)return false;ensure();trigger=source||document.activeElement;
 if(!dialog.open)returnScroll=scrollY;
 const relative=target.pathname+target.search+target.hash;target.searchParams.set('embedded','1');
 // Replace child navigations so the iframe does not add entries to the
 // browser's joint history and consume the parent's one-step close action.
 if(openedURL!==target.href){finishOpening?.('superseded');finishOpening=startMeasure('player-profile-opening');openedURL=target.href;replaceFrame(target.href);dialog.querySelector('[data-context-status]').textContent='Loading cached player research…';}
 if(!dialog.open)dialog.showModal();
 if(push){const parent=new URL(location.href);parent.searchParams.set('playerDetail',relative);history.pushState({...history.state,courtsidePlayerResearch:relative},'',parent);}
 return true;
}
document.addEventListener('click',event=>{
 if(event.defaultPrevented||event.button!==0||event.metaKey||event.ctrlKey||event.altKey||event.shiftKey)return;
 const el=event.target.closest('[data-profile],[data-research],a[href]');if(!el||el.disabled||el.hasAttribute('download')||el.target==='_blank')return;
 if(el.matches('a[data-mobile-section]')||el.closest('.md-secondary'))return;
 const value=el.matches('a[href]')?el.href:buttonResearchURL(el.dataset);if(!targetURL(value))return;
 event.preventDefault();event.stopImmediatePropagation();openPlayerResearch(value,el);
},true);
window.addEventListener('popstate',event=>{
 const value=history.state?.courtsidePlayerResearch||new URL(location.href).searchParams.get('playerDetail');
 // A research-only history entry must not navigate or dismiss its parent
 // workflow (including an already-open Bet Log dialog). Real page/game
 // navigation still reaches the application's normal history handlers.
 if(!value&&!returning&&!dialog?.open)return;
 event.stopImmediatePropagation();returning=false;
 if(value)openPlayerResearch(value,null,{push:false});else if(dialog?.open){closing=true;dialog.close();}
},{capture:true});
const direct=new URL(location.href).searchParams.get('playerDetail');if(direct)queueMicrotask(()=>openPlayerResearch(direct,null,{push:false}));
