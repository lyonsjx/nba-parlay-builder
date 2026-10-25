import {esc,matchupLabel} from './sports-identity.mjs';
import {ticketHTML} from './live-tracker.mjs';
export const replayURL=id=>`/courtside-replay.html?ticket=${encodeURIComponent(id)}`;
export function position(value,length){return Math.min(Math.max(0,length-1),Math.max(0,Math.trunc(Number(value)||0)));}
export function checkpoints(report){return report.frames.map((f,index)=>({label:f.label,index,kind:f.kind})).filter(f=>['start','period','final'].includes(f.kind));}
export function replayTicket(report,index){
 const f=report.frames[position(index,report.frames.length)],final=f.kind==='final',t=report.ticket;
 return {...t,legs:f.legs,total:f.total,hit:f.hit,miss:f.miss,remaining:f.outstanding-f.miss,
  status:final?(report.nbaOutcome==='won'?'nba-won':report.nbaOutcome==='lost'?'nba-lost':'review'):'live',
  bookmakerStatus:t.settlement?.status,
  games:[{id:report.gameId,label:report.label,status:final?3:2,statusText:final?'NBA final':f.label,
  completed:final,providerState:final?'post':'in',period:f.period,clock:f.clock?f.label.split(' · ')[1]:f.kind==='start'?'Tipoff':'Period checkpoint',
  away:{score:f.score?.[0]},home:{score:f.score?.[1]},source:report.mode==='final-only'?'Final NBA box score only':'NBA historical '+report.mode,
  lastSuccessAt:report.sourceAt||report.finalSourceAt,corrections:[]} ]};
}
export function renderFrame(report,index){
 const ticket=replayTicket(report,index);
 // Reuse the Live Tracker's milestone rows, progress bars, identity assets and states.
 return ticketHTML(ticket,{open:true}).replace('Live progress and NBA grading do not confirm a bookmaker payout.','NBA outcomes do not confirm a bookmaker payout.');
}
export function summaryHTML(report){
 const t=report.ticket, money=v=>Number.isFinite(v)?new Intl.NumberFormat('en-CA',{style:'currency',currency:'CAD'}).format(v):'Not recorded';
 const quote=t.quotedAmerican==null?'No exact ticket quote recorded':`Recorded exact quote ${t.quotedAmerican>0?'+':''}${esc(t.quotedAmerican)}`;
 return `<div class="cr-matchup">${matchupLabel(report.label,{size:32})}<span>NBA final ${esc(report.frames.at(-1).score?.join('–')||'score unavailable')}</span></div><div class="cr-facts"><span>${esc(t.book==='fanduel'?'FanDuel':t.book==='bet365'?'bet365':t.book)} · ${t.scope==='wager'?'Recorded wager':'Research / hypothetical record'}</span><span>${money(t.stake)} ${t.funding==='bonus'?'free-bet face value':'stake'} · ${esc(t.boostPercent??0)}% profit boost</span><span>${quote}</span></div>`;
}
