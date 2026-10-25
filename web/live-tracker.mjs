import {esc,matchupLabel,playerAvatar} from './sports-identity.mjs';
export const LEG_LABELS={hit:'Hit',progress:'In progress',miss:'Final miss',unavailable:'Unavailable',review:'Under review'};
export const TICKET_LABELS={'nba-won':'All milestones confirmed · NBA final','nba-lost':'Final miss · NBA graded',pregame:'Pregame',review:'Under review',reached:'All reached · awaiting NBA final',unavailable:'Live totals unavailable',live:'In progress'};
export function timeLabel(value){const d=new Date(value);return value&&Number.isFinite(+d)?d.toLocaleTimeString('en-CA',{hour:'numeric',minute:'2-digit',second:'2-digit',timeZoneName:'short'}):'No successful refresh yet';}
export function periodLabel(game){
 if(/postpon|suspend|cancel|delay/i.test((game.statusText||'')+' '+(game.providerStatus||'')))return /postpon|suspend|cancel|delay/i.test(game.statusText||'')?game.statusText:(game.providerStatus||'Play interrupted').replace(/^STATUS_/,'').toLowerCase();
 if(game.status===3)return game.statusText||'Final';
 if(game.halftime)return 'Halftime';
 if(game.status===2)return `${game.period>4?`${game.period-4}OT`:`Q${game.period||'?'}`} · ${game.clock||'Clock unavailable'}`;
 return game.statusText||'Pregame';
}
export function reportFresh(report,now=Date.now()){
 const at=Date.parse(report?.generatedAt);return Number.isFinite(at)&&now-at<=90000&&now-at>=-5000&&!report.error;
}
export function scoreLabel(game){
 if(game.status===1)return '';
 const valid=[game.away?.score,game.home?.score].every(v=>Number.isInteger(v)&&v>=0);
 if(game.status===3&&!(game.completed===true&&game.providerState==='post'))return 'Final score unavailable';
 return valid?`${game.away.score}–${game.home.score}`:'Score unavailable';
}
export function visibleTickets(report,date='all'){
 const priority={live:0,reached:0,review:1,unavailable:2,pregame:3,'nba-won':4,'nba-lost':4};
 return (report.tickets||[]).filter(t=>date==='all'||t.date===date).sort((a,b)=>(priority[a.status]??9)-(priority[b.status]??9)||String(a.id).localeCompare(String(b.id)));
}
export function ticketHTML(ticket,{open=false,stale=false}={}){
 const total=ticket.total||ticket.legs.length,miss=ticket.miss||0;
 const achieved=stale?ticket.legs.filter(l=>l.status==='hit'&&!l.provisional).length:ticket.hit;
 const title=stale?'Saved progress · updates delayed':TICKET_LABELS[ticket.status]||'Under review';
 const unfinished=ticket.legs.filter(l=>l.remaining>0&&['progress','unavailable','review'].includes(l.status));
 const remainingText=unfinished.length===1?`${unfinished[0].name} needs ${unfinished[0].remaining} ${unfinished[0].metric==='FG3M'?'threes':unfinished[0].metric.toLowerCase()}`:miss?`${miss} final ${miss===1?'miss':'misses'}`:`${Math.max(0,total-achieved)} remaining`;
 return `<details class="lt-ticket" data-ticket="${esc(ticket.id)}" ${open?'open':''}><summary><span class="lt-ticket-heading"><span class="lt-book">${esc(ticket.book==='fanduel'?'FanDuel':ticket.book==='bet365'?'bet365':'Book needs review')} · ${ticket.funding==='bonus'?'Free bet':'Cash wager'}</span><strong>${ticket.games.map(g=>matchupLabel(g.label,{size:24})).join(' · ')}</strong><span class="lt-game-times">${ticket.games.map(g=>`<span>${esc(periodLabel(g))}${scoreLabel(g)?` · ${esc(scoreLabel(g))}`:''}</span>`).join('')}</span></span><span class="lt-ticket-progress"><b>${achieved} of ${total}</b><span>legs achieved</span><span class="lt-expand">Details ⌄</span></span><span class="lt-progress-track"><span style="width:${Math.min(100,Math.max(0,achieved/Math.max(total,1)*100))}%"></span></span><span class="lt-ticket-footer"><span class="lt-state ${esc(stale?'unavailable':ticket.status)}">${esc(title)}</span><span>${esc(remainingText)}</span></span></summary><div class="lt-ticket-body">${ticket.legs.map(l=>{
 const delayed=stale&&l.provisional,status=delayed?'unavailable':l.status,target=l.threshold;
 const pct=Number.isFinite(l.current)&&target>0?Math.max(0,Math.min(100,l.current/target*100)):0;
 return `<div class="lt-leg"><div class="lt-player">${playerAvatar(l,{size:32})}<span><b>${esc(l.name||'Unknown player')}</b><small>${esc(l.team||'Team unverified')} · ${esc(target)}+ ${esc(l.metric==='FG3M'?'3PM':l.metric)}</small></span></div><div class="lt-stat"><strong>${esc(l.current??'—')}<small> / ${esc(target)}</small></strong><span>${l.remaining===null?'No reliable total':l.remaining===0?'Milestone reached':`${esc(l.remaining)} needed`}</span></div><div class="lt-leg-bottom"><span class="lt-state ${esc(status)}">${esc(LEG_LABELS[status]||'Under review')}</span><span>${esc(delayed?'Saved statistic; updates delayed.':l.reason)}</span></div><div class="lt-leg-track"><span class="${esc(status)}" style="width:${pct}%"></span></div><small class="lt-source">${esc(l.source||'Awaiting reliable statistics')} · ${esc(timeLabel(l.sourceAt))}${l.provisional?' · provisional':''}</small></div>`;
 }).join('')}<div class="lt-evidence">${ticket.games.map(g=>`<p><b>${esc(g.label)}</b> · ${esc(g.source||'Live feed not yet available')}<br>Last successful refresh: ${esc(timeLabel(g.lastSuccessAt))}${g.error?`<br><span class="lt-warning">${esc(g.error)} Retrying automatically.</span>`:''}</p>${g.corrections?.length?`<details><summary>Statistic revisions · ${g.corrections.length}</summary>${g.corrections.map(c=>`<p>${esc(ticket.legs.find(l=>String(l.playerId)===c.playerId)?.name||'Player '+c.playerId)} · ${esc(c.metric)}: ${esc(c.before)} → ${esc(c.after)}<br><small>${esc(c.kind)} · ${esc(c.source)} · ${esc(timeLabel(c.at))}</small></p>`).join('')}</details>`:''}`).join('')}<p>${ticket.cashConfirmed?`Bookmaker settlement recorded by user: ${esc(ticket.bookmakerStatus)}.`:'Sportsbook cash settlement is unconfirmed.'} Live progress and NBA grading do not confirm a bookmaker payout.</p>${['nba-won','nba-lost'].includes(ticket.status)&&ticket.games.length===1?`<p><a href="/courtside-replay.html?ticket=${encodeURIComponent(ticket.id)}">Replay this game →</a></p>`:''}<a href="/?view=builder#bets">Open original bet log →</a></div></div></details>`;
}
