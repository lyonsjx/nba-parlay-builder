// Slip presentation only; selection, eligibility and price freshness stay with their owners.
import {esc,playerAvatar} from './sports-identity.mjs';
import {formatAmerican} from './points-math.mjs';
import {pregameMarkup} from './pregame-intelligence.mjs';

export function slipLegMarkup(row,{unit,status,live=false,progress='',now=Date.now()}={}){
 const pick=`${row.threshold}+ ${unit||row.metric}`,name=row.name||'Player';
 const identity=`${playerAvatar(row,{size:24})}<span class="slip-leg-copy"><span class="slip-leg-name">${esc(name)}</span><span class="slip-leg-pick">${esc(pick)}<span class="slip-leg-game"> · ${esc(row.gameLabel)}</span></span></span>`;
 const research=row.playerId?`<button type="button" class="player-research-link slip-leg-research" data-profile="${esc(row.playerId)}" data-profile-metric="${esc(row.metric||'PTS')}" data-research-target="${esc(row.threshold)}" data-research-contract="${esc(row.id)}" data-research-from="slip" data-explorer-game="${esc(row.gameId||'')}" data-explorer-book="${esc(row.book||'')}" aria-label="Research ${esc(name)}, ${esc(pick)} · research and compare">${identity}</button>`:`<span class="slip-leg-research">${identity}</span>`;
 const priceNote=status==='current'?(live?'Live feed':''):status==='final'?'Final · saved price':status==='unavailable'?'Not currently offered':'Saved price';
 const priceLabel=status==='current'?(live?'Live':''):status==='final'?'Final · saved':status==='unavailable'?'Unavailable':'Saved';
 return `<div class="point-slip-leg compact-slip-leg"><div class="slip-leg-main">${research}</div><span class="slip-leg-price" aria-label="${esc(formatAmerican(row.american))} American odds${priceNote?', '+esc(priceNote):''}">${esc(formatAmerican(row.american))}${priceLabel?`<small title="${esc(priceNote)}">${esc(priceLabel)}</small>`:''}</span><button type="button" data-remove="${esc(row.id)}" aria-label="Remove ${esc(name)}, ${esc(pick)}">×</button>${pregameMarkup(row,now,{compact:true})}${progress?`<small class="slip-current">${esc(progress)}</small>`:''}</div>`;
}
