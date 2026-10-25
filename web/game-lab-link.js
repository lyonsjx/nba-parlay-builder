// A selected-game navigation link only. No market, probability or slip mutations.
const link=document.getElementById('open-game-lab'),rail=document.getElementById('tonight-games');
function sync(){const q=new URLSearchParams(location.search),game=q.get('game')||'',book=q.get('book')||'fanduel';if(!link)return;link.hidden=!/^\d{10}$/.test(game);link.href='/game-lab.html?'+new URLSearchParams({game,book});}
if(rail)new MutationObserver(sync).observe(rail,{childList:true,subtree:true,attributes:true,attributeFilter:['class','aria-pressed']});
document.addEventListener('change',()=>queueMicrotask(sync));addEventListener('popstate',sync);sync();
