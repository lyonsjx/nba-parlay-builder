import {buttonResearchURL} from './player-explorer.mjs';
import {startMeasure} from './performance-client.mjs';
let dialog,frame,trigger,returnPosition,returning=false,queuedOpen=null,openedURL='',finishOpening=null,session=0,context=null;
function targetURL(value){try{const u=new URL(value,location.href);return u.origin===location.origin&&u.pathname==='/player-explorer.html'?u:null;}catch{return null;}}
function position(){return {x:scrollX,y:scrollY,grid:document.getElementById('points-grid-wrap')?.scrollLeft||0,gridY:document.getElementById('points-grid-wrap')?.scrollTop||0,slip:document.querySelector('.points-slip')?.scrollTop||0};}
function restore(){
 if(!returnPosition)return;
 window.scrollTo({left:returnPosition.x,top:returnPosition.y,behavior:'instant'});
 const grid=document.getElementById('points-grid-wrap');if(grid){grid.scrollLeft=returnPosition.grid;grid.scrollTop=returnPosition.gridY;}
 const slip=document.querySelector('.points-slip');if(slip)slip.scrollTop=returnPosition.slip;
 const contract=context?.focusContract||context?.replaceId;
 const replacement=context?.from==='slip'&&contract?document.querySelector(`#points-slip-legs [data-research-contract="${CSS.escape(contract)}"]`):null;
 const player=context?.player?document.querySelector(`#points-grid-wrap [data-market-info="${CSS.escape(context.player)}"]`):null;
 const fallback=document.querySelector(context?.from==='slip'?'#points-slip-legs [data-profile]':'#points-grid-wrap [data-market-info]');
 (trigger?.isConnected?trigger:replacement||player||fallback)?.focus({preventScroll:true});
}
function ensure(){
 if(dialog)return;
 dialog=document.createElement('dialog');dialog.className='player-context-dialog';dialog.id='player-research-dialog';dialog.setAttribute('aria-labelledby','player-context-title');
 dialog.innerHTML='<header><button type="button" data-player-context-close>← Back to odds</button><h2 id="player-context-title">Player research</h2></header><p role="status" data-context-status>Loading player research…</p>';
 document.body.append(dialog);
 dialog.querySelector('[data-player-context-close]').onclick=()=>closeResearch();
 dialog.addEventListener('cancel',event=>{event.preventDefault();closeResearch();});
 dialog.addEventListener('close',()=>{if(!dialog.open&&openedURL)closeResearch();});
 window.addEventListener('message',event=>{
  if(event.origin!==location.origin||event.source!==frame?.contentWindow||!dialog.open)return;
  const value=event.data;
  if(value?.type==='courtside-research-ready'){finishOpening?.(value.status==='failed'?'failed':'ready');finishOpening=null;dialog.querySelector('[data-context-status]').hidden=value.status!=='failed';dialog.querySelector('[data-context-status]').textContent=value.status==='failed'?'Research unavailable. Return to your saved view or retry.':'';}
  if(value?.type==='courtside-research-context'){dialog.querySelector('[data-player-context-close]').textContent=context.from==='slip'?'← Back to My Slip':`← Back to ${typeof value.title==='string'&&value.title.length<80?value.title+' odds':'odds'}`;}
  if(value?.type==='courtside-research-close')closeResearch();
  if(value?.type==='courtside-research-select'){
   if(typeof value.requestId!=='string'||value.requestId.length>80)return;
   const turn=session,requestId=value.requestId;
   const reply=result=>{if(dialog.open&&session===turn){if(result.ok)context.focusContract=value.id;frame.contentWindow.postMessage({type:'courtside-research-selected',requestId,...result},location.origin);}};
   document.dispatchEvent(new CustomEvent('courtside:research-select',{detail:{game:context.game,book:context.book,replaceId:context.replaceId,id:value.id,metric:value.metric,american:value.american,decimal:value.decimal,isCurrent:()=>dialog.open&&session===turn,reply}}));
  }
  if(value?.type==='courtside-research-market'){
   let u;try{u=new URL(value.url,location.origin);}catch{return;}if(u.origin!==location.origin||u.pathname!=='/'||!u.searchParams.get('marketContract'))return;
   closeResearch(false);location.assign(u.pathname+u.search+u.hash);
  }
 });
}
function closeResearch(moveBack=true){
 if(!dialog?.open&&!openedURL)return;
 ++session;document.body.classList.remove('research-open');finishOpening?.('cancelled');finishOpening=null;openedURL='';frame?.remove();frame=null;
 if(dialog.open)dialog.close();
 if(moveBack){if(history.state?.courtsidePlayerResearch){returning=true;history.back();}else{const u=new URL(location.href);u.searchParams.delete('playerDetail');history.replaceState(history.state,'',u);}}
 restore();requestAnimationFrame(()=>{if(!dialog.open)restore();});
}
export function openPlayerResearch(value,source,{push=true}={}){
 if(returning&&push){queuedOpen={value,source};return true;}

 const target=targetURL(value);if(!target)return false;ensure();
 if(!frame){frame=document.createElement('iframe');frame.title='Player research and comparison';frame.setAttribute('sandbox','allow-scripts allow-same-origin allow-forms allow-downloads');dialog.append(frame);openedURL='';}
 if(!dialog.open){trigger=source||document.activeElement;returnPosition=position();}
 ++session;context={player:target.searchParams.get('player')||'',game:target.searchParams.get('game')||'',book:target.searchParams.get('book')||'fanduel',replaceId:target.searchParams.get('from')==='slip'?target.searchParams.get('replace')||'':'',from:target.searchParams.get('from')||'odds'};
 const relative=target.pathname+target.search+target.hash;target.searchParams.set('embedded','1');target.searchParams.set('slipActions',document.getElementById('points-slip-legs')?'1':'0');
 if(openedURL!==target.href){finishOpening?.('superseded');finishOpening=startMeasure('player-profile-opening');openedURL=target.href;frame.contentWindow.location.replace(target.href);dialog.querySelector('[data-context-status]').hidden=false;dialog.querySelector('[data-context-status]').textContent='Loading player research…';}
 dialog.querySelector('[data-player-context-close]').textContent=context.from==='slip'?'← Back to My Slip':'← Back to odds';
 if(!dialog.open)dialog.showModal();document.body.classList.add('research-open');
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
 if(!value&&!returning&&!dialog?.open)return;
 event.stopImmediatePropagation();returning=false;
 if(value)openPlayerResearch(value,null,{push:false});else if(dialog?.open)closeResearch(false);else restore();
 if(queuedOpen){const next=queuedOpen;queuedOpen=null;openPlayerResearch(next.value,next.source);}
},{capture:true});
const direct=new URL(location.href).searchParams.get('playerDetail');if(direct)queueMicrotask(()=>openPlayerResearch(direct,null,{push:false}));
