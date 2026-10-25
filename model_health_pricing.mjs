// Read-only batch adapter around the exact production quote/evidence validators.
import fs from 'node:fs';
import {checkExactQuote} from './web/sgp-pricing.mjs';
import {evaluateCompatibility} from './web/sgp-compatibility.mjs';
import {legDecimal,decimalOdds} from './web/points-math.mjs';
try{
 const {evidence,now}=JSON.parse(fs.readFileSync(0,'utf8'));if(!Array.isArray(evidence)||evidence.length>1000)throw new Error('Monitoring evidence batch exceeds limit');
 const superseded=new Set(evidence.map(e=>e.supersedes).filter(Boolean));
 const result=evidence.filter(e=>!superseded.has(e.id)).map(e=>{
  const q=e.quote,c=evaluateCompatibility(e.legs,{evidence,now}),historic=q?checkExactQuote(q,e.legs,e.terms,{now:Date.parse(q.observedAt)}):{valid:false,reason:'Missing exact quote'},fresh=q?checkExactQuote(q,e.legs,e.terms,{now}):{valid:false,reason:'Missing exact quote'};
  const atObservation=evaluateCompatibility(e.legs,{evidence,now:Date.parse(e.observedAt)});
  const valid=!atObservation.conflictingObservations&&atObservation.status!=='confirmed-rejected'&&historic.valid&&e.scope==='ticket'&&['accepted','redundant'].includes(e.status)&&q?.allLegsAccepted;
  const relationship=new Set(e.legs.map(l=>l.playerId)).size<e.legs.length?'same-player multi-stat':'different players';
  return {id:e.id,book:e.book,scope:e.scope,status:e.status,currentStatus:c.status,sourceType:e.sourceType,observedAt:e.observedAt,ticketId:e.ticketId,relationship,validAtObservation:!!valid,freshNow:!!valid&&fresh.valid,invalidReason:valid?fresh.reason:historic.reason||'Quote not accepted for this exact ticket',ratio:valid?decimalOdds(q.american)/e.legs.reduce((p,l)=>p*legDecimal(l),1):null,quotedReturn:valid?historic.returned:null,terms:e.terms,legs:e.legs};
 });process.stdout.write(JSON.stringify(result));
}catch(e){process.stderr.write(String(e.message).slice(0,500));process.exitCode=1;}
