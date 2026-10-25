import {latestExactQuote,checkExactQuote} from './sgp-pricing.mjs';
import {evaluateCompatibility} from './sgp-compatibility.mjs';
import {payout} from './lab-frontier.mjs';
export function pricingFor(ticket,settings,evidence=[],now=Date.now()){
 const terms={...settings,boost:settings.promotion?.boostPercent||settings.boost||0};
 const compatibility=evaluateCompatibility(ticket.legs,{book:settings.book,evidence,now});
 if(ticket.legs.some(l=>l.gameStatus!==1||!Number.isFinite(Date.parse(l.startsAt))||Date.parse(l.startsAt)<=now))return {basis:'hypothetical',valid:false,returned:ticket.returned,hypotheticalReturn:ticket.returned,reason:'Pregame quote no longer current: game started or timing unknown',compatibility};
 const quote=latestExactQuote(evidence,ticket.legs,terms,{now});
 const superseded=new Set(evidence.map(e=>e.supersedes).filter(Boolean));
 const previous=evidence.filter(e=>!superseded.has(e.id)).flatMap(e=>[e.quote,e.baseQuote]).filter(q=>q?.book===settings.book&&q.ticketId===ticket.id).sort((a,b)=>Date.parse(b.observedAt)-Date.parse(a.observedAt))[0];
 const checked=checkExactQuote(quote||previous,ticket.legs,terms,{now});
 if(!checked.valid||compatibility.blocked||compatibility.conflictingObservations)return {basis:'hypothetical',valid:false,returned:ticket.returned,hypotheticalReturn:ticket.returned,reason:checked.reason||'Compatibility needs confirmation',compatibility};
 const p=terms.promotion;
 if(p&&(checked.decimal<p.minOdds||p.maxOdds!=null&&checked.decimal>p.maxOdds))return {basis:'hypothetical',valid:false,returned:ticket.returned,hypotheticalReturn:ticket.returned,reason:'Exact quote does not qualify for the configured boost',compatibility};
 const returned=payout(checked.decimal,terms);
 return {basis:'sportsbook-quoted',valid:true,quote,compatibility,returned,hypotheticalReturn:ticket.returned,ratio:checked.decimal/ticket.decimal,returnDifference:returned-ticket.returned,impliedProbability:1/checked.decimal,modelExpectedProfit:ticket.probability*returned-(settings.funding==='bonus'?0:settings.stake),observedAt:quote.observedAt};
}
// Price bases remain separate: no definitive ranking of unquoted over quoted.
export function quotedComparison(tickets,settings,evidence,now){return tickets.map(t=>({ticketId:t.id,...pricingFor(t,settings,evidence,now)})).filter(p=>p.valid).sort((a,b)=>b.modelExpectedProfit-a.modelExpectedProfit);}
