// Research requests are separate from optimizer decisions and journal logging.
import {ticketIdentity} from './candidate-pool.mjs';
import {decimalOdds} from './points-math.mjs';
const compact=leg=>({...Object.fromEntries(['book','gameId','playerId','metric','threshold','american','decimal','checkedAt','startsAt'].map(k=>[k,leg[k]])),recommendation:Object.fromEntries(['estimatedHit','lower','upper','version'].map(k=>[k,leg.recommendation?.[k]]))});
export function collectionTickets(result){
 const tickets=new Map();
 const add=(t,group,objective)=>{if(!t)return;let r=tickets.get(t.id);if(!r){r={legs:t.legs.map(compact),groups:[],objectives:[]};tickets.set(t.id,r);}if(!r.groups.includes(group))r.groups.push(group);if(objective&&!r.objectives.includes(objective))r.objectives.push(objective);};
 result.alternatives.forEach(t=>add(t,'displayed'));
 for(const [objective,values] of Object.entries(result.objectives))add(values[0],'objective',objective);
 (result.researchSample||[]).forEach(t=>add(t,'sample'));
 return [...tickets.values()];
}
async function post(path,payload){
 const response=await fetch('/api/shadow/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),signal:AbortSignal.timeout(30000)});
 const data=await response.json();if(!response.ok)throw new Error(data.error||'Research archive unavailable');return data;
}
export function setupShadow({getState,getSlip,getPool}){
 let timer=null,quote=null,revision=0,sampleLimit=12;
 // Controls load independently; their failure cannot delay a live comparison.
 void fetch('/api/shadow/config',{signal:AbortSignal.timeout(10000)}).then(r=>r.ok?r.json():null).then(c=>{if(Number.isInteger(c?.sampleLimit))sampleLimit=c.sampleLimit;}).catch(()=>{});
 const status=document.getElementById('shadow-collection-status'),quoteStatus=document.getElementById('shadow-quote-status');
 const say=(element,message,error=false)=>{if(!element)return;element.textContent=message;element.classList.toggle('research-warning',error);};
 const beginResearch=()=>{const s=getState();return post('context',{book:s.book,season:s.season,type:s.type,coverage:getPool?.().coverage||[]});};
 const quoteKey=s=>JSON.stringify([ticketIdentity(s.legs),s.quoted.trim(),Number(s.stake),Number(s.boost),!!s.quoteNeedsCheck,s.funding||'cash']);
 const currentQuote=()=>quote&&quote.key===quoteKey(getSlip())?quote.id:null;
 async function archiveResearch({result,params,research}){
  const quoteId=currentQuote();say(status,'Saving research forecasts…');
  research=await research;
  if(research?.error){say(status,'Research warning: '+research.error,true);return;}
  let extra=0;const tickets=collectionTickets(result).filter(t=>!t.groups.includes('sample')||extra++<(research?.sampleLimit??sampleLimit));if(!tickets.length){say(status,'No complete tickets to archive.');return;}
  say(status,'Saving research forecasts…');
  try{
   const receipt=await post('archive',{contextId:research.contextId,tickets,settings:{book:params.book,stake:params.stake,returnGoal:params.returnGoal,boost:params.boost,legCount:params.legCount},search:{...result.search,sampling:result.sampling},quoteId});
   const message=`Research: ${receipt.stored} new forecasts · ${receipt.duplicates} repeated snapshots · ${receipt.eligible} pregame eligible · ${receipt.unavailableDependency} dependency unavailable.`;
   say(status,message+(receipt.warnings.length?' '+receipt.warnings.join(' '):''),!!receipt.warnings.length);
  }catch(error){say(status,'Research warning: forecasts were not confirmed saved. '+error.message,true);}
 }
 function captureQuote(){
  clearTimeout(timer);const seq=++revision;quote=null;const slip=getSlip();
  if(slip.funding==='bonus'){say(quoteStatus,'Free-bet quotes stay outside the cash-stake research cohort.');return;}
  if(!slip.quoted.trim()||!slip.legs.length){say(quoteStatus,'');return;}
  timer=setTimeout(async()=>{
   const key=quoteKey(slip);
   try{
    decimalOdds(slip.quoted);
    const saved=await post('quote',{book:slip.legs[0].book,legs:slip.legs.map(compact),american:Number(slip.quoted),stake:Number(slip.stake),boost:Number(slip.boost)});
    if(seq!==revision||key!==quoteKey(getSlip()))return;
    quote={id:saved.quoteId,key};say(quoteStatus,'Exact-ticket quote saved for research.');
    // A quote is an additional timestamped forecast, never retroactively applied
    // to the primary prediction or migrated to a different selected milestone.
    const research=await beginResearch();
    if(seq!==revision||key!==quoteKey(getSlip()))return;
    const result=await post('archive',{contextId:research.contextId,tickets:[{legs:slip.legs.map(compact),groups:['quoted-slip'],objectives:[]}],
     settings:{book:slip.legs[0].book,stake:Number(slip.stake),returnGoal:Number(slip.returnGoal),boost:Number(slip.boost),legCount:slip.legs.length},quoteId:saved.quoteId});
    say(quoteStatus,`Exact-ticket quote saved · ${result.eligible?'pregame forecast saved':'excluded from pregame evaluation'}.`+(result.warnings.length?' '+result.warnings.join(' '):''),!!result.warnings.length);
   }catch(error){if(seq===revision)say(quoteStatus,'Research quote warning: '+error.message,true);}
  },650);
 }
 return {beginResearch,archiveResearch,captureQuote,researchSampleLimit:()=>sampleLimit,quoteSettingsChanged:()=>{clearTimeout(timer);revision++;quote=null;say(quoteStatus,'Stake or boost changed. Re-enter the sportsbook quote to save a new research quote.');}};
}
