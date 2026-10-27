// Supplemental pregame metadata. Never edits source prices, probabilities or slips.
export function availabilityBlocked(row,now=Date.now()){
 const a=row?.pregame?.availability;
 return a?.confirmedUnavailable===true&&Number.isFinite(Date.parse(a.blockedUntil))&&Date.parse(a.blockedUntil)>now&&Date.parse(row.startsAt)>now;
}
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let players=new Map(),started=false;
const key=r=>JSON.stringify([String(r.gameId),String(r.playerId),r.team]);
export function withPregame(row){const p=players.get(key(row));return p?{...row,pregame:p.pregame}:row;}
// Compact ticket rows surface specific warnings, not missing-data badges.
function slipWarningLabel(row,now){
 const p=row?.pregame,a=p?.availability,at=Date.parse(p?.assessedAt);
 const recent=Number.isFinite(at)&&at<=now&&now-at<=1200000;
 const current=recent&&a?.current===true&&Date.parse(a.validUntil)>now;
 const labels=[];
 if(availabilityBlocked(row,now))labels.push('Confirmed Out');
 else if(a?.conflict)labels.push(current?'Availability conflict':'Saved availability conflict');
 else if(['Out','Doubtful','Questionable','Probable'].includes(a?.status))labels.push((current?'':'Saved: ')+a.status);
 if(p?.lineup?.changed)labels.push((recent?'':'Saved: ')+'Lineup changed');
 if(['possible','sustained'].includes(p?.rotation?.state)&&p.rotation.label)labels.push((recent&&p.rotation.historyCurrent!==false?'':'Saved: ')+p.rotation.label+' (statistical)');
 else{
  const specific={'Team or playing-time role changed':'Role changed','Recent minutes vary substantially':'Variable minutes','Recent minutes shifted up':'Minutes up','Recent minutes shifted down':'Minutes down','Team is on a back-to-back':'Back-to-back'};
  const roles=(p?.role?.warnings||[]).filter(w=>Object.hasOwn(specific,w)).map(w=>specific[w]);
  if(roles.length)labels.push((recent?'':'Saved: ')+roles.join(' · '));
 }
 return [...new Set(labels)].join(' · ');
}
export function pregameMarkup(input,now=Date.now(),{compact=false}={}){
 const row=withPregame(input),p=row?.pregame,a=p?.availability,role=p?.role;
 const stale=a?.evidence?.length&&!a.current||a?.validUntil&&Date.parse(a.validUntil)<=now||p?.assessedAt&&now-Date.parse(p.assessedAt)>1200000;
 const status=stale?'Stale availability':a?.conflict?'Availability conflict':a?.status||'Unknown availability';
 const warnings=[...(a?.warnings||[]),...(role?.warnings||[]),...(p?.rotation?.warnings||[]),...(p?.lineup?.warnings||[])];
 const tag=availabilityBlocked(row,now)?'Confirmed Out':status;
 const rotation=['possible','sustained'].includes(p?.rotation?.state)?p.rotation.label+' (statistical)':null;
 const label=compact?slipWarningLabel(row,now):[tag,p?.lineup?.changed?'Lineup changed':null,rotation|| (role?.warnings?.length?'Role uncertainty':p?.lineup?.confirmed?'Confirmed starter':p?.lineup?.status==='Projected starter'?'Projected starter':null)].filter(Boolean).join(' · ');
 if(!label)return '';
 const date=x=>x?new Date(x).toLocaleString('en-CA',{timeZone:'America/Toronto'})+' ET':'Not retrieved';
 return `<details class="pregame-context ${availabilityBlocked(row,now)?'pregame-out':a?.conflict?'pregame-conflict':''}" data-pregame-player="${esc(row?.playerId||'unknown')}"><summary>${esc(label)}</summary><div><p>${esc([...new Set(warnings)].join(' · ')||'No additional role flag detected.')} Milestone probabilities are unchanged.</p><p>Checked ${esc(date(p?.assessedAt))} · Retrieved ${esc(date(p?.retrievedAt))} · ${a?.current?'Current at that check':'No current verified designation'}</p>${(a?.evidence||[]).map(e=>`<p>${esc(e.source)}: ${esc(e.status)} · Reported ${esc(date(e.reportedAt))}</p>`).join('')}<p>Lineup: ${esc(p?.lineup?.status||'Unknown')}. ${esc(p?.lineup?.reason||'')}</p>${role?.sample?`<p>Earlier ${role.sample} appearances: mean ${role.last10Mean?.toFixed(1)} min; SD ${role.last10SD?.toFixed(1)}; observed 10–90% range ${role.p10?.toFixed(1)}–${role.p90?.toFixed(1)}. ${role.teamRestDays==null?'Team rest unknown':role.teamRestDays+' team rest days'}. Descriptive, not a minutes prediction.</p>`:''}</div></details>`;
}
export function startPregame(changed,fetcher=globalThis.fetch){
 if(started)return;started=true;let busy=false;
 const refresh=async()=>{if(busy||document.visibilityState==='hidden')return;busy=true;try{const r=await fetcher('/api/pregame',{cache:'no-store'});if(!r.ok)return;const data=await r.json();players=new Map((data.players||[]).map(p=>[key(p),p]));changed?.();document.dispatchEvent(new CustomEvent('courtside-pregame',{detail:{snapshotId:data.snapshotId,retrievedAt:data.retrievedAt}}));}catch{}finally{busy=false;}};
 void refresh();setInterval(refresh,30000);document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')void refresh();});
}
