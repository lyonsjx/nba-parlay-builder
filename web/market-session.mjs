// Derived lifecycle only: the app's selected ID and authoritative schedule remain the state source.
import {esc} from './sports-identity.mjs';
export function marketSession(gameId,games){
 if(!Array.isArray(games))return {mode:'loading',parked:false};
 const selected=games.find(g=>g.id===gameId),allFinished=games.length>0&&games.every(g=>g.status===3);
 if(allFinished)return {mode:'slate-finished',parked:true,title:'Tonight’s games are finished',message:'Review your tickets and results. Pregame picks will return with the next slate.',canReview:!!selected};
 if(!games.length)return {mode:'off-day',parked:true,title:'No NBA games scheduled today',message:'Your tickets and past results are still available. The schedule updates automatically.',canReview:false};
 if(gameId&&!selected)return {mode:'rollover',parked:true,title:'The schedule has moved on',message:'Your previous matchup is no longer on this schedule. View results or choose an upcoming game below.',canReview:false};
 if(selected?.status===3)return {mode:'game-finished',parked:true,title:'This game is finished',message:'Review the final result or choose another matchup. Pregame picks are closed for this game.',canReview:true};
 return {mode:selected?.status===2?'live':selected?'pregame':'select',parked:false};
}
export function sessionMarkup(session,{gameId='',games=[],reviewing=false}={}){
 if(!session.parked)return '';
 const hasUpcoming=games.some(g=>g.status===1),hasLive=games.some(g=>g.status===2);
 return `<h3>${esc(session.title)}</h3><p>${esc(session.message)}</p><div class="ux-state-actions"><button type="button" class="md-button primary" data-ux-action="review-results">View results</button>${hasUpcoming||hasLive?`<button type="button" class="button-outline" data-ux-action="choose-game">${hasUpcoming?'Choose an upcoming game':'Choose a live game'}</button>`:''}${session.canReview?`<button type="button" class="text-button" data-session-reference aria-controls="points-results" aria-expanded="${reviewing}">${reviewing?'Hide saved markets':'Saved markets'}</button>`:''}</div><details><summary>Session details</summary><p>${gameId?'Saved matchup ID: '+esc(gameId)+'. ':''}No different matchup was selected automatically. Saved prices are references, and completed games do not need a price refresh.</p></details>`;
}

// Roll an expired/restored selection forward without changing a valid current matchup.
export function nextMatchup(gameId,games,{keepFinished=false}={}){
 if(!Array.isArray(games))return gameId;
 const selected=games.find(g=>g.id===gameId);
 if(selected&&(selected.status!==3||keepFinished))return gameId;
 return [...games].filter(g=>g.status===1).sort((a,b)=>(a.startsAt||'Z').localeCompare(b.startsAt||'Z')||a.id.localeCompare(b.id))[0]?.id||gameId;
}
