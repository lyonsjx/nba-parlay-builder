import {summarizeCoverage} from './market-coverage.mjs';
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export function setupMarketCoverage({getState,getBoards,getSession}){
 const host=document.createElement('details');host.id='points-coverage';host.className='market-coverage';host.innerHTML='<summary><span id="coverage-summary">Coverage loading…</span><span class="coverage-expand">Details ⌄</span></summary><div id="coverage-details"></div>';document.querySelector('.prop-toolbar').after(host);
 let data=null,key='',controller=null,last=0,busy=false;
 function render(){
  const state=getState();host.hidden=!state.game||getSession?.().parked;if(host.hidden)return;
  const c=summarizeCoverage(getBoards(),state,data),book=state.book==='fanduel'?'FanDuel':'bet365',status=c.status[0].toUpperCase()+c.status.slice(1),teams=Object.entries(c.teams).map(([t,n])=>`${n} ${t}`).join(' · ');
  document.getElementById('coverage-summary').textContent=`${c.offeredPlayers} players with current offers${c.savedOnly?` · ${c.savedOnly} saved only`:''} · ${c.loaded}/4 categories loaded · Coverage ${status}${c.unmatched?' · '+c.unmatched+' unverified identities':''}`;
  host.dataset.status=c.status;
  document.getElementById('coverage-details').innerHTML=`<p><strong>${esc(book)}</strong> · ${esc(teams||'Team counts unavailable')} · ${c.suppliedPlayers} supplied players across loaded categories. Counts are distinct players, not roster size.</p><p>Last successful source observation: ${c.lastSuccessful?esc(new Date(c.lastSuccessful).toLocaleString()):'Unavailable'}. ${c.missing.length?'Not loaded / failed: '+esc(c.missing.join(', '))+'.':'All four category responses loaded.'} Successful responses do not establish complete sportsbook coverage. Optimizer proof concerns the loaded eligible pool.</p><div class="coverage-table-scroll"><table><thead><tr><th>Category</th><th>Source players</th><th>Parsed</th><th>In API</th><th>Unverified</th><th>Coverage</th></tr></thead><tbody>${c.categories.map(({metric,profile:p,loaded,loading,players,unmatched})=>`<tr><th>${metric}</th><td>${p?.counts?.rawPlayers??'—'}</td><td>${p?.counts?.parsedPlayers??'—'}</td><td>${players??'—'}</td><td>${unmatched??'—'}</td><td>${esc(p?.status||'Not loaded')}${loading?' · loading':''}${p?.sourceAt?' · '+esc(new Date(p.sourceAt).toLocaleTimeString()):''}</td></tr>`).join('')}</tbody></table></div><ul>${[...new Set(c.categories.flatMap(c=>[...(c.profile?.reasons||[]),...(c.profile?.anomaly?.reasons||[]),...(c.profile?.error?[c.profile.error]:[])]))].map(r=>`<li>${esc(r)}</li>`).join('')||'<li>Provider completeness cannot be independently established.</li>'}</ul>${c.unmatched?'<p>Model estimate unavailable — identity not verified. The supplied offers remain visible and are excluded from model-dependent recommendations.</p>':''}<p class="coverage-note">Freshness, market coverage and recommendation eligibility are separate. Hit probability, odds, edge and history filters never remove players from the market table.</p>`;
 }
 function sync(){
  const state=getState(),next=state.book+'|'+state.game;
  if(next!==key){key=next;controller?.abort();controller=null;busy=false;data=null;last=0;}
  render();
  if(!state.game||getSession?.().parked||getSession?.().mode==='loading'){controller?.abort();return;}if(busy||Date.now()-last<30000)return;
  const version=key;controller=new AbortController();const signal=controller.signal;busy=true;last=Date.now();
  fetch('/api/market-coverage?'+new URLSearchParams({game:state.game,book:state.book}),{cache:'no-store',signal}).then(async r=>{if(!r.ok)throw Error('Coverage metadata unavailable');return r.json();}).then(v=>{if(version===key){data=v;render();}}).catch(()=>{}).finally(()=>{if(version===key)busy=false;});
 }
 setInterval(()=>{if(document.visibilityState==='visible')sync();},30000);return {sync};
}
