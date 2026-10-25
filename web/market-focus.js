// Navigation only: never clicks a price or changes the user's slip.
const id=new URLSearchParams(location.search).get('marketContract');
if(id&&id.length<=200){
 let observer=null,timer=null;
 function stop(){observer?.disconnect();clearTimeout(timer);}
 function find(){
  const root=document.getElementById('points-results');if(!root)return;
  const button=root.querySelector(`button[data-point="${CSS.escape(id)}"]`);
  if(!button||button.disabled)return;
  stop();button.classList.add('market-focus-highlight');button.focus({preventScroll:true});button.scrollIntoView({block:'center',inline:'center',behavior:'auto'});
  const message=document.createElement('p');message.className='market-focus-message';message.role='status';message.textContent='Milestone opened from the heatmap. Review the current price before adding it to your slip.';root.before(message);
 }
 observer=new MutationObserver(find);observer.observe(document.body,{childList:true,subtree:true});find();
 timer=setTimeout(()=>{stop();const root=document.getElementById('points-results');if(root&&!root.querySelector('.market-focus-highlight')){const p=document.createElement('p');p.className='market-focus-message';p.role='status';p.textContent='The selected milestone is not available in the current board. No selection was added.';root.before(p);}},40000);
 window.addEventListener('pagehide',stop,{once:true});
}
