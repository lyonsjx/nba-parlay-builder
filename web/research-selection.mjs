// Manual research actions only. Forecasts, ranking and automatic selection are unchanged.
import {priceAvailable,priceSelectable,isInPlay} from './points-math.mjs';
import {availabilityBlocked} from './pregame-intelligence.mjs';

export function applyResearchSelection({legs,book,gameId,game,replaceId='',row,now=Date.now()}){
 const matchedTeam=game?.id===gameId&&[game.away,game.home].find(t=>t?.abbreviation===row?.team&&Number(t.id)===Number(row?.teamId));
 if(!row||row.book!==book||row.gameId!==gameId||!matchedTeam||!/^\d{1,8}$/.test(String(row.playerId||''))||row.identityStatus==='conflict')throw Error('This offer no longer matches the selected game and sportsbook.');
 if(!priceAvailable(row,now)||!priceSelectable(row)||isInPlay(row,now)||!(Date.parse(row.startsAt)>now))throw Error('A fresh pregame price is required. Check the odds grid before adding this leg.');
 const a=row.pregame?.availability;
 if(availabilityBlocked(row,now)||a?.conflict||(a?.current&&a.status==='Out'&&Date.parse(a.validUntil)>now))throw Error('This player has an availability restriction. Review the current report.');
 if(replaceId&&!legs.some(l=>l.id===replaceId&&l.book===book&&l.gameId===gameId))throw Error('The original leg has changed. Reopen research from your slip.');
 const kept=legs.filter(l=>l.id!==replaceId);
 if(kept.some(l=>l.id===row.id))throw Error('That leg is already in your slip.');
 if(kept.some(l=>l.gameId===row.gameId&&String(l.playerId)===String(row.playerId)&&l.metric===row.metric))throw Error('Your slip already has a target for this player and stat. Open that leg to replace it.');
 if(kept.length>=8)throw Error('Your slip already has eight legs. Choose a leg to replace.');
 if(replaceId)return legs.map(l=>l.id===replaceId?{...row}:l);
 return [...legs,{...row}];
}

export function researchSelectionStamp(legs){return JSON.stringify(legs.map(l=>[l.book,l.id]).sort((a,b)=>JSON.stringify(a).localeCompare(JSON.stringify(b))));}
