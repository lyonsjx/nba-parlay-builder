// Diagnostics only: no slip mutation, navigation, provider calls or forced reload.
const release=document.querySelector('meta[name="courtside-release"]')?.content;
const assets=document.querySelector('meta[name="courtside-assets"]')?.content;
const backend=document.querySelector('meta[name="courtside-backend"]')?.content;
let running=false;
async function check(){
 if(running||document.visibilityState!=='visible'||!assets)return;
 running=true;
 try{
  const q=new URLSearchParams({assets,release:release||'',backend:backend||''});
  const response=await fetch('/api/version?'+q,{cache:'no-store'});
  if(!response.ok)throw Error('Version check unavailable');
  const version=await response.json();
  document.documentElement.dataset.courtsideRelease=release||'unversioned';
  document.documentElement.dataset.courtsideAssets=assets;
  document.documentElement.dataset.courtsideVersionState=version.frontend.browserMatches===false?'stale':version.complete?'current':'incomplete';
  window.dispatchEvent(new CustomEvent('courtside:version',{detail:version}));
 }catch{document.documentElement.dataset.courtsideVersionState='unavailable';}
 finally{running=false;}
}
void check();setInterval(check,60000);
document.addEventListener('visibilitychange',()=>void check());
