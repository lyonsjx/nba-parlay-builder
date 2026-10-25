import {requestJSON,requestId} from './workflow-client.mjs';
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export function setupReconciliation({getBets,onSaved}){
 const summary=document.getElementById('bet-log-summary');if(!summary)return;
 const open=document.createElement('button');open.type='button';open.className='button-outline';open.textContent='Reconcile completed wagers';summary.after(open);
 const dialog=document.createElement('dialog');dialog.className='reconcile-dialog';dialog.id='cash-reconciliation';dialog.setAttribute('aria-labelledby','reconcile-title');
 dialog.innerHTML='<header><h2 id="reconcile-title">Confirm actual sportsbook returns</h2><button type="button" data-close aria-label="Close cash reconciliation">× Close</button></header><p>NBA results and logged odds cannot prove cash received. Select only wagers whose sportsbook records you checked. Enter actual credited cash; leave unknown amounts blank.</p><form><div data-rows></div><label class="reconcile-confirm"><input type="checkbox" data-confirm required> I verified every selected result and cash amount against the underlying sportsbook records.</label><div class="reconcile-actions"><button type="button" data-zero>Set selected verified losses to $0</button><button type="submit">Save verified settlements</button></div></form><p data-status role="status" aria-live="polite"></p>';
 document.body.append(dialog);let snapshot=[],saving=false,pending=null,returnFocus=null;
 const status=t=>dialog.querySelector('[data-status]').textContent=t;
 function render(){snapshot=getBets().filter(t=>!t.archived&&t.accounting?.scope==='wager'&&!t.accounting.pendingOutcome&&!t.accounting.confirmed);
  dialog.querySelector('[data-rows]').innerHTML=snapshot.map((b,i)=>`<section class="reconcile-row" data-row="${i}"><label><input type="checkbox" data-selected> <b>${esc(b.book||b.legs?.[0]?.book)} · ${esc(b.legs?.[0]?.gameLabel||b.id.slice(0,8))}</b> · ${esc(b.placedOn||b.createdAt.slice(0,10))}</label><small>NBA result: ${esc(b.settlement.status)} · Stake $${Number(b.stake).toFixed(2)} ${b.funding==='bonus'?'bonus':'cash'}</small><label>Verified sportsbook result<select data-result>${['won','lost','void','refunded','cashout'].map(s=>`<option value="${s}" ${s===b.settlement.status?'selected':''}>${s}</option>`).join('')}</select></label><label>Actual cash credited · CAD<input data-return type="number" min="0" max="1000000000" step="0.01" inputmode="decimal" placeholder="Unknown until checked"></label><label>Bookmaker reference / note<input data-note maxlength="300"></label></section>`).join('')||'<p>No completed wagers are waiting for confirmation. Pending games stay in the bet log.</p>';
  dialog.querySelector('[data-confirm]').checked=false;
 }
 open.addEventListener('click',()=>{returnFocus=document.activeElement;render();status('');dialog.showModal();});
 dialog.querySelector('[data-close]').addEventListener('click',()=>dialog.close());dialog.addEventListener('close',()=>returnFocus?.focus());
 dialog.querySelector('[data-zero]').addEventListener('click',()=>{
  if(!dialog.querySelector('[data-confirm]').checked){status('Check the verification statement only after reviewing the sportsbook records.');return;}
  let n=0;for(const r of dialog.querySelectorAll('[data-row]'))if(r.querySelector('[data-selected]').checked&&r.querySelector('[data-result]').value==='lost'){r.querySelector('[data-return]').value='0';n++;}
  status(`${n} selected loss amount(s) set to $0. Review and save explicitly.`);
 });
 dialog.querySelector('form').addEventListener('submit',async event=>{
  event.preventDefault();if(saving)return;
  const records=[];for(const r of dialog.querySelectorAll('[data-row]')){
   if(!r.querySelector('[data-selected]').checked)continue;const b=snapshot[Number(r.dataset.row)],returned=r.querySelector('[data-return]').value;
   if(returned===''){status('Enter the actual cash credited for every selected wager; unknown amounts cannot be confirmed.');return;}
   records.push({id:b.id,status:r.querySelector('[data-result]').value,returned,note:r.querySelector('[data-note]').value,expectedStatus:b.settlement.status,expectedRevision:b.settlement.cashRevision||0});
  }
  if(!records.length){status('Select completed wagers whose sportsbook records you verified.');return;}
  if(!dialog.querySelector('[data-confirm]').checked){status('Confirm that you checked every selected sportsbook record.');return;}
  const key=JSON.stringify(records);if(!pending||pending.key!==key)pending={key,id:requestId()};saving=true;event.submitter.disabled=true;status('Saving verified cash settlements…');
  try{const result=await requestJSON('/api/bets/reconcile',{data:{requestId:pending.id,confirmed:true,records}});await onSaved();render();status(`${result.confirmed} verified settlement(s) saved with correction history. Pending wagers were not confirmed.`);pending=null;}
  catch(e){status(e.message);}finally{saving=false;if(event.submitter?.isConnected)event.submitter.disabled=false;}
 });
}
