import {buttonResearchURL} from './player-explorer.mjs';
let dialog,frame,trigger,returnScroll=0,closing=false,openedURL='';
function targetURL(value){try{const u=new URL(value,location.href);return u.origin===location.origin&&u.pathname==='/player-explorer.html'?u:null;}catch{return null;}}
function ensure(){
 if(dialog)return;
 dialog=document.createElement('dialog');dialog.className='player-context-dialog';dialog.id='player-research-dialog';dialog.setAttribute('aria-labelledby','player-context-title');
 dialog.innerHTML='<header><h2 id="player-context-title">Player research</h2><button type="button" data-player-context-close aria-label="Close player research">× Close</button></header><p role="status" data-context-status>Loading cached player research…</p><iframe title="Player research and milestone heatmaps" sandbox="allow-scripts allow-same-origin allow-forms allow-downloads"></iframe>';
 document.body.append(dialog);frame=dialog.querySelector('iframe');
 dialog.querySelector('[data-player-context-close]').addEventListener('click',()=>dialog.close());
 dialog.addEventListener('close',()=>{
  frame.src='about:blank';openedURL='';if(!closing){if(history.state?.courtsidePlayerResearch)history.back();else{const u=new URL(location.href);u.searchParams.delete('playerDetail');history.replaceState(history.state,'',u);}}
  closing=false;window.scrollTo({top:returnScroll,behavior:'instant'});if(trigger?.isConnected)trigger.focus({preventScroll:true});
 });
 frame.addEventListener('load',()=>{dialog.querySelector('[data-context-status]').textContent=frame.src==='about:blank'?'':'Historical research · your game, sportsbook and slip remain unchanged.';});
 window.addEventListener('message',event=>{
  if(event.origin!==location.origin||event.source!==frame.contentWindow)return;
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
 if(openedURL!==target.href){frame.src=target.href;openedURL=target.href;dialog.querySelector('[data-context-status]').textContent='Loading cached player research…';}
 if(!dialog.open)dialog.showModal();
 if(push){const parent=new URL(location.href);parent.searchParams.set('playerDetail',relative);history.pushState({...history.state,courtsidePlayerResearch:relative},'',parent);}
 return true;
}
document.addEventListener('click',event=>{
 if(event.defaultPrevented||event.button!==0||event.metaKey||event.ctrlKey||event.altKey||event.shiftKey)return;
 const el=event.target.closest('[data-profile],[data-research],a[href]');if(!el||el.disabled||el.hasAttribute('download')||el.target==='_blank')return;
 const value=el.matches('a[href]')?el.href:buttonResearchURL(el.dataset);if(!targetURL(value))return;
 event.preventDefault();event.stopImmediatePropagation();openPlayerResearch(value,el);
},true);
window.addEventListener('popstate',()=>{
 const value=history.state?.courtsidePlayerResearch||new URL(location.href).searchParams.get('playerDetail');
 if(value)openPlayerResearch(value,null,{push:false});else if(dialog?.open){closing=true;dialog.close();}
});
const direct=new URL(location.href).searchParams.get('playerDetail');if(direct)queueMicrotask(()=>openPlayerResearch(direct,null,{push:false}));
