// Exact-ticket observations; individual-price products never become actual quotes.
import {ticketIdentity,contractKey} from './candidate-pool.mjs';
import {legDecimal,decimalOdds,priceAvailable} from './points-math.mjs';
import {cashWinnings} from './ticket-funding.mjs';
export const QUOTE_TTL_MS=900000;
export const financialTerms=g=>({stake:Number(g.stake),boost:Number(g.boost||0),funding:g.funding||'cash',bonusStakeReturned:g.funding==='bonus'&&!!g.bonusStakeReturned});
export const priceSignature=legs=>JSON.stringify(legs.map(l=>[contractKey(l),legDecimal(l)]).sort((a,b)=>a[0].localeCompare(b[0])));
export function quoteSnapshot(legs,american,terms,{observedAt=new Date().toISOString(),sourceType='user-observation',allLegsAccepted=true}={}){
 decimalOdds(american);
 return {book:legs[0]?.book,ticketId:ticketIdentity(legs),legs:structuredClone(legs),american:Number(american),observedAt,sourceType,allLegsAccepted,terms:financialTerms(terms)};
}
export function checkExactQuote(quote,legs,terms,{now=Date.now(),requireFreshPrices=true}={}){
 try{
  if(quote?.termsConfirmed===false)return {valid:false,reason:'Funding and boost terms for this quote were not confirmed'};
  if(!quote||!quote.allLegsAccepted||!['user-observation','sportsbook-response'].includes(quote.sourceType))return {valid:false,reason:'No confirmed exact-ticket quote'};
  if(quote.book!==legs[0]?.book||legs.some(l=>l.book!==quote.book)||quote.ticketId!==ticketIdentity(legs)||quote.ticketId!==ticketIdentity(quote.legs))return {valid:false,reason:'Selections or sportsbook changed'};
  const age=now-Date.parse(quote.observedAt);
  if(!Number.isFinite(age)||age< -120000||age>QUOTE_TTL_MS)return {valid:false,reason:'Quote observation is stale'};
  if(priceSignature(legs)!==priceSignature(quote.legs))return {valid:false,reason:'Individual prices changed'};
  if(requireFreshPrices&&legs.some(l=>!priceAvailable(l,now)))return {valid:false,reason:'Relevant markets need a fresh price check'};
  if(JSON.stringify(financialTerms(terms))!==JSON.stringify(financialTerms(quote.terms)))return {valid:false,reason:'Stake, boost or funding terms changed'};
  const decimal=decimalOdds(quote.american),returned=cashWinnings(decimal,financialTerms(terms));
  return {valid:true,decimal,returned,observedAt:quote.observedAt,expectedProfit:legs.reduce((p,l)=>p*(l.recommendation?.estimatedHit/100),1)*returned-(terms.funding==='bonus'?0:Number(terms.stake)),sourceType:quote.sourceType};
 }catch{return {valid:false,reason:'Invalid exact-ticket quote'};}
}
export function latestExactQuote(evidence,legs,terms,options={}){
 const superseded=new Set(evidence.map(e=>e.supersedes).filter(Boolean));
 return evidence.filter(e=>!superseded.has(e.id)).flatMap(e=>[e.quote,e.baseQuote]).filter(Boolean).sort((a,b)=>Date.parse(b.observedAt)-Date.parse(a.observedAt)).find(q=>checkExactQuote(q,legs,terms,options).valid)||null;
}
