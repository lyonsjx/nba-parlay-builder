// Aggregate server-normalized integer cents; never reinterpret an NBA grade as cash.
export const VERSION='bet-accounting-v1';
export function summarizeAccounting(records){
 const active=records.filter(t=>!t.archived),rows=active.map(t=>t.accounting).filter(r=>r?.version===VERSION&&r.scope==='wager');
 const missing=active.filter(t=>!t.accounting||t.accounting.version!==VERSION).length;
 const confirmed=rows.filter(r=>r.confirmed),cashConfirmed=confirmed.filter(r=>r.funding==='cash');
 const total=(rs,key)=>rs.reduce((n,r)=>n+(Number.isSafeInteger(r[key])?r[key]:0),0);
 const stake=total(rows,'cashStakeCents'),cs=total(confirmed,'cashStakeCents'),cr=total(confirmed,'actualReturnedCents');
 const cashReturn=total(cashConfirmed,'actualReturnedCents'),comparison=rows.filter(r=>r.comparisonReturnedCents!==null);
 const xs=total(comparison,'cashStakeCents'),xr=total(comparison,'comparisonReturnedCents');
 const invalid=rows.filter(r=>!r.valid).length,complete=rows.length>0&&confirmed.length===rows.length&&!invalid&&!missing;
 const settled=rows.filter(r=>!r.pendingOutcome),toConfirm=settled.filter(r=>!r.confirmed),settledStake=total(settled,'cashStakeCents'),settledReconciled=settled.length>0&&!toConfirm.length&&settled.every(r=>r.valid)&&!missing;
 return {tickets:rows.length,archivedExcluded:records.filter(t=>t.archived).length,researchExcluded:active.length-rows.length-missing,missing,invalid,
  stake,bonus:total(rows,'bonusStakeCents'),confirmed:confirmed.length,unconfirmed:rows.length-confirmed.length+missing,
  toConfirm:toConfirm.length,toConfirmCash:toConfirm.filter(r=>r.funding==='cash').length,settledStake,settledReconciled,
  realizedReturn:settledReconciled?cr:null,realizedNet:settledReconciled?cr-settledStake:null,realizedRoi:settledReconciled&&settledStake?(cr-settledStake)/settledStake:null,
  confirmedStake:cs,confirmedReturn:cr,confirmedNet:cr-cs,confirmedRoi:cs?(cashReturn-cs)/cs:null,
  bonusReturn:total(confirmed.filter(r=>r.funding==='bonus'),'actualReturnedCents'),complete,
  returned:complete?cr:null,net:complete?cr-stake:null,roi:complete&&stake?(cr-stake)/stake:null,
  wins:rows.filter(r=>r.outcome==='won').length,losses:rows.filter(r=>r.outcome==='lost').length,
  confirmedWins:confirmed.filter(r=>r.outcome==='won').length,confirmedLosses:confirmed.filter(r=>r.outcome==='lost').length,
  pending:rows.filter(r=>r.pendingOutcome).length,voids:confirmed.filter(r=>r.outcome==='void').length,
  refunds:confirmed.filter(r=>r.outcome==='refunded').length,cashouts:confirmed.filter(r=>r.outcome==='cashout').length,
  comparisonTickets:comparison.length,comparisonStake:xs,comparisonReturn:xr,comparisonNet:xr-xs,comparisonRoi:xs?(xr-xs)/xs:null};
}
export function accountingSummaryHTML(records,{money,escape:esc}){
 const s=summarizeAccounting(records),d=v=>money(v/100),pct=v=>v===null?'—':(v*100).toFixed(2)+'%';
 const facts=[['Logged wagers',s.tickets],['Total cash staked',s.invalid?'Incomplete':d(s.stake)],
  ['Settled cash returned',s.settledReconciled?d(s.realizedReturn):'—'],['Realized net P/L · settled',s.settledReconciled?d(s.realizedNet):'—'],
  ['ROI · settled cash stake',pct(s.realizedRoi)],['Wins / losses · NBA or entered',`${s.wins} / ${s.losses}`],
  ['Pending outcomes',s.pending],['Settled wagers to reconcile',s.toConfirm]];
 const cards=facts.map(([k,v])=>`<div><span>${esc(k)}</span><strong class="${v==='Unreconciled'?'financial-unknown':''}">${esc(v)}</strong></div>`).join('');
 const warning=s.unconfirmed||s.invalid||s.missing?`<p class="financial-warning" role="status"><b>Unreconciled cash results.</b> ${s.toConfirm} completed wager(s) need sportsbook confirmation (${s.toConfirmCash} cash-funded). ${s.pending} outcome(s) are still pending and are not settlements due for confirmation. Calculated results below are not verified realized money.</p>`:'';
 const scope=`<p>${s.archivedExcluded} archived record(s) excluded; review separately if they represent real wagers. ${s.researchExcluded} research/hypothetical record(s) excluded. Free-bet face value ${d(s.bonus)}; cash cost $0.00. ${s.invalid+s.missing} invalid or unavailable accounting record(s).</p>`;
 return cards+`<div class="financial-reconciliation">${warning}<p><b>Confirmed subtotal (${s.confirmed}/${s.tickets} wagers, user-reported):</b> ${d(s.confirmedReturn)} cash returned − ${d(s.confirmedStake)} cash staked = <b>${d(s.confirmedNet)} net</b>. ${s.confirmedWins} win(s), ${s.confirmedLosses} loss(es), ${s.voids} void(s), ${s.refunds} refund(s), ${s.cashouts} cash-out(s). This subtotal does not establish the result of unconfirmed wagers.</p><details><summary>Calculated comparison &amp; accounting basis</summary><p><b>Outcomes at logged odds / entered returns:</b> ${d(s.comparisonReturn)} gross − ${d(s.comparisonStake)} cash stakes = <b>${d(s.comparisonNet)} net</b>; ${pct(s.comparisonRoi)} return/stake ROI including any bonus winnings, across ${s.comparisonTickets} resolved wager(s). This mixes NBA-calculated amounts with entered settlements and is not verified profit.</p><p>Confirmed cash-wager ROI on its matched stake cohort: ${pct(s.confirmedRoi)}. Bonus-bet cash returned: ${d(s.bonusReturn)} separately. All amounts CAD. Actual return means the amount the sportsbook credited, including returned cash stake where applicable; profit = return − cash outlay. A logged ticket quote is not evidence of payment.</p>${scope}</details></div>`;
}
