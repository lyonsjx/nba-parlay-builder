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
 const available=s.comparisonTickets>0,unpriced=s.tickets-s.pending-s.comparisonTickets;
 const facts=[['Logged wagers',s.tickets],['Total cash staked · all wagers',s.invalid||s.missing?'Incomplete':d(s.stake)],
  ['Cash returned · tracked',available?d(s.comparisonReturn):'—'],['Net P/L · tracked',available?d(s.comparisonNet):'—'],
  ['ROI · settled cash stake',available?pct(s.comparisonRoi):'—'],['Wins / losses · NBA or entered',`${s.wins} / ${s.losses}`],
  ['Pending outcomes',s.pending],['Settled cash stake · tracked',available?d(s.comparisonStake):'—']];
 const cards=facts.map(([k,v])=>`<div><span>${esc(k)}</span><strong>${esc(v)}</strong></div>`).join('');
 const warning=s.invalid||s.missing||unpriced?`<p class="financial-warning" role="status"><b>Some accounting data is unavailable.</b> ${unpriced} completed wager(s) have no usable return; ${s.invalid+s.missing} invalid or missing accounting record(s). Totals include only resolved wagers with usable amounts. Review affected tickets; unknown returns are not counted as $0.</p>`:'';
 const scope=`<p>${s.archivedExcluded} archived record(s) excluded; review separately if they represent real wagers. ${s.researchExcluded} research/hypothetical record(s) excluded. Free-bet face value ${d(s.bonus)}; cash cost $0.00. ${s.invalid+s.missing} invalid or unavailable accounting record(s).</p>`;
 return cards+`<div class="financial-reconciliation">${warning}<p><b>Automatic P/L:</b> ${s.comparisonTickets} resolved wager(s). NBA results use the logged stake, odds and profit boost; recorded actual payouts take precedence. Pending wagers are excluded from returns, net P/L and ROI. No manual confirmation is needed.</p><details><summary>Recorded cash settlements &amp; accounting basis</summary><p>Tracked totals combine calculated returns and recorded payouts; they are not independently verified sportsbook cash receipts. Net P/L = tracked return − matched settled cash stake. Free-bet winnings count as cash returned with $0 cash stake.</p><p><b>Recorded actual-payout subtotal (${s.confirmed}/${s.tickets} wagers, user-reported):</b> ${d(s.confirmedReturn)} returned − ${d(s.confirmedStake)} cash staked = <b>${d(s.confirmedNet)} net</b>. ${s.confirmedWins} win(s), ${s.confirmedLosses} loss(es), ${s.voids} void(s), ${s.refunds} refund(s), ${s.cashouts} cash-out(s). This subtotal is separate from automatic calculations.</p><p>Recorded cash-wager ROI: ${pct(s.confirmedRoi)}. Recorded free-bet cash returned: ${d(s.bonusReturn)}. All amounts CAD. If a sportsbook pays a different amount, use “Record payout / correction” on that ticket. Saving retains correction history.</p>${scope}</details></div>`;
}
