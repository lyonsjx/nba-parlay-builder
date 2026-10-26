import {stateView} from './ux-states.mjs';
import {ticketHTML,timeLabel,visibleTickets,reportFresh} from './live-tracker.mjs';
import {setIdentityHTML} from './sports-identity.mjs';
const $=id=>document.getElementById(id);
let report=null,timer=null,busy=false,initial=true,networkError=false,controller=null,failures=0;
function render(){
 if(!report)return;
 const stale=networkError||!reportFresh(report),date=$('lt-date').value;
 const tickets=visibleTickets(report,date),open=new Set([...document.querySelectorAll('.lt-ticket[open]')].map(d=>d.dataset.ticket));
 const active=tickets.filter(t=>!['pregame','nba-won','nba-lost'].includes(t.status)).length;
 $('lt-status').textContent=report.loading?'Starting the live observer…':stale?'Updates delayed. Showing saved statistics; retrying automatically.':`Automatic updates · Observer checked ${timeLabel(report.generatedAt)} · Individual game refresh times are shown inside each ticket.`;
 $('lt-status').classList.toggle('is-delayed',stale&&!report.loading);
 $('lt-overview').innerHTML=`<span><b>${tickets.length}</b> recorded tickets</span><span><b>${active}</b> active / unresolved</span><span><b>${tickets.filter(t=>t.status==='pregame').length}</b> pregame</span>`;
 const focused=document.activeElement?.closest('[data-ticket]')?.dataset.ticket;
 setIdentityHTML($('lt-tickets'),tickets.length?tickets.map((t,i)=>ticketHTML(t,{open:open.has(t.id)||(initial&&i===0),stale})).join(''):stateView({kind:report.loading?'loading':'empty',title:report.loading?'Starting the live observer':'No recorded wagers for this slate',reason:report.loading?'Waiting for the existing NBA observer. No live statistics are inferred.':'Only recorded wagers appear here. Select another recorded date above or review the wager journal.',actions:[{action:'review-results',label:'Review Results'}]}));
 if(focused)document.querySelector(`[data-ticket="${CSS.escape(focused)}"]>summary`)?.focus({preventScroll:true});
 if(!report.loading)initial=false;
}
async function refresh(){
 if(document.hidden||busy)return;
 busy=true;controller=new AbortController();const timeout=setTimeout(()=>controller.abort(),10000);
 try{
  const response=await fetch('/api/live-tracker',{cache:'no-store',signal:controller.signal});if(!response.ok)throw Error('Unavailable');
  const next=await response.json();if(!Array.isArray(next.tickets))throw Error('Invalid tracker response');
  const dates=[...new Set([next.today,...(next.dates||[])].filter(Boolean))],previous=$('lt-date').value;
  $('lt-date').replaceChildren(new Option('All recorded wagers','all'),...dates.map(d=>new Option(d+(d===next.today?' · today':''),d)));
  const active=next.tickets.some(t=>!['pregame','nba-won','nba-lost'].includes(t.status));
  $('lt-date').value=report&&dates.includes(previous)?previous:report&&previous==='all'?'all':active?'all':next.tickets.some(t=>t.date===next.today)?next.today:next.dates?.[0]||next.today||'all';
  report=next;networkError=false;failures=0;render();
 }catch(error){networkError=true;failures++;if(report)render();else{$('lt-status').textContent='Live observer unavailable. Retrying automatically; no statistics have been invented.';$('lt-status').classList.add('is-delayed');$('lt-tickets').innerHTML=stateView({kind:'unavailable',title:'Live statistics are unavailable',reason:'The saved observer did not respond. This is not a lost ticket. Automatic retries slow down after failures.',actions:[{action:'retry-live',label:'Retry live view'}],detail:error.message});}}
 finally{clearTimeout(timeout);busy=false;controller=null;clearTimeout(timer);if(!document.hidden)timer=setTimeout(refresh,Math.min(120000,15000*2**Math.min(failures,3)));}
}
document.addEventListener('click',e=>{if(e.target.closest('[data-ux-action=retry-live]'))refresh();});
$('lt-date').addEventListener('change',render);
document.addEventListener('visibilitychange',()=>{clearTimeout(timer);if(document.hidden)controller?.abort();else{render();refresh();}});
window.addEventListener('online',refresh);
refresh();
