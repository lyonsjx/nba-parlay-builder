import {requestJSON,requestId} from './workflow-client.mjs';
import {ticketIdentity} from './candidate-pool.mjs';
export function setupPricingCapture({getSnapshot}){
 const input=document.getElementById('ticket-quote');if(!input)return;
 const area=document.createElement('div');area.className='pricing-capture';area.style.cssText='display:grid;gap:6px;margin-top:10px';area.innerHTML='<button type="button" class="button-outline" data-pricing-save>Save checked pricing quote</button><small>Confirms every selection is included at these pre-boost odds. No wager is placed. Corrections are saved separately.</small><p role="status" data-pricing-status></p>';input.closest('.ticket-quote-options').append(area);
 const button=area.querySelector('button'),message=area.querySelector('[role=status]');let pending=null,last=null;
 async function save(automatic=false){
  const s=getSnapshot();if(!s.quoted?.trim()||s.legs.length<2){if(!automatic)message.textContent='Choose at least two selections and enter the actual unboosted ticket odds first.';return;}
  const identity=ticketIdentity(s.legs),terms=s.terms;
  // Auto-collect subsequent checked-quote edits only for the explicitly confirmed ticket.
  if(automatic&&last?.identity!==identity)return;
  const body={book:s.book,legs:s.legs.map(l=>Object.fromEntries(['id','book','gameId','playerId','name','metric','threshold','american','decimal','checkedAt','updatedAt','startsAt','gameStatus','priceStale','offerUnavailable'].filter(k=>k in l).map(k=>[k,l[k]]))),american:s.quoted,terms,allLegsAccepted:true,quoteNeedsCheck:s.quoteNeedsCheck,quoteBasis:'pre-boost',...(last?.identity===identity?{supersedes:last.id}:{})};
  const fingerprint=JSON.stringify({...body,supersedes:undefined});if(last?.fingerprint===fingerprint){if(!automatic)message.textContent='This exact checked quote is already saved.';return;}
  if(pending?.fingerprint!==fingerprint)pending={fingerprint,body:{...body,requestId:requestId()}};
  const request=pending;button.disabled=true;
  try{const v=await requestJSON('/api/pricing/observations',{data:request.body});last={id:v.observation.id,identity,fingerprint};message.textContent='Pricing quote saved · '+new Date(v.observation.observedAt).toLocaleTimeString()+'.'+(v.observation.pricingComparable?' Individual prices matched.':' Preserved with data-quality flags.');pending=null;}
  catch(e){message.textContent=e.message+' Use Save checked pricing quote to retry.';}finally{button.disabled=false;}
 }
 button.addEventListener('click',()=>void save());input.addEventListener('change',()=>void save(true));
}
