import {ticketIdentity,contractKey,playerStatKey,validContract} from './candidate-pool.mjs';
import {legDecimal} from './points-math.mjs';

// Copy selections without letting a quote migrate to a different contract set.
// Stake, boost, book-specific draft fields and journal records stay with callers.
export function replaceTicketSelections(draft,selections){
 if(!Array.isArray(selections)||!selections.length||selections.length>8||selections.some(l=>!validContract(l)))throw new Error('Copy one to eight supported milestones.');
 if(new Set(selections.map(l=>l.book)).size!==1)throw new Error('Keep each ticket with one sportsbook.');
 if(new Set(selections.map(playerStatKey)).size!==selections.length)throw new Error('A player and stat can have only one target per game.');
 selections.forEach(legDecimal);
 const changed=ticketIdentity(draft.legs)!==ticketIdentity(selections);
 const previous=new Map(draft.legs.map(l=>[contractKey(l),l]));
 const moved=!changed&&selections.some(l=>legDecimal(l)!==legDecimal(previous.get(contractKey(l))));
 return {...draft,legs:selections,quoted:changed?'':draft.quoted,quoteNeedsCheck:changed?false:!!draft.quoteNeedsCheck||!!draft.quoted?.trim()&&moved};
}
