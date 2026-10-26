import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {accountingSummaryHTML,summarizeAccounting} from '../web/bet-accounting.mjs';
const r=(outcome,returned,over={})=>({accounting:{version:'bet-accounting-v1',scope:'wager',valid:true,funding:'cash',cashStakeCents:2500,bonusStakeCents:0,confirmed:false,pendingOutcome:false,outcome,comparisonReturnedCents:returned,...over}});
const html=rows=>accountingSummaryHTML(rows,{money:v=>'$'+v.toFixed(2),escape:String});
test('automatic wins and losses immediately yield return, matched stake, net and ROI',()=>{
 const rows=[r('won',20000),r('lost',0)],before=structuredClone(rows),s=summarizeAccounting(rows),h=html(rows);
 assert.equal(s.comparisonReturn,20000);assert.equal(s.comparisonStake,5000);assert.equal(s.comparisonNet,15000);assert.equal(s.comparisonRoi,3);assert.match(h,/<strong>\$150\.00<\/strong>/);assert.match(h,/<strong>300\.00%<\/strong>/);assert.deepEqual(rows,before);assert.equal(s.confirmed,0);assert.equal(s.realizedNet,null);
});
test('actual payout keeps precise credited amount, overriding rounded logged odds',()=>{
 const rows=[r('won',30848,{confirmed:true,actualReturnedCents:30848,actualNetCents:28348}),r('lost',0)];
 const h=html(rows);assert.match(h,/<strong>\$308\.48<\/strong>/);assert.match(h,/<strong>\$258\.48<\/strong>/);assert.doesNotMatch(h,/\$308\.25/);
});
test('boosted calculated returns are consumed from settlement without applying boost twice',()=>{const t={...r('won',27688),boostPercent:30};assert.equal(summarizeAccounting([t]).comparisonNet,25188);assert.match(html([t]),/\$276\.88/);});
test('pending and review outcomes have no financial loss and no zero return',()=>{
 for(const outcome of ['pending','review','unverified']){const t=r(outcome,null,{pendingOutcome:true});const h=html([t]);assert.equal(summarizeAccounting([t]).comparisonTickets,0);assert.match(h,/<span>Net P\/L · tracked<\/span><strong>—/);}
 const s=summarizeAccounting([r('won',20000),r('pending',null,{pendingOutcome:true})]);assert.equal(s.stake,5000);assert.equal(s.comparisonStake,2500);assert.equal(s.comparisonNet,17500);
});
test('free bet face value is never cash cost; losses cost zero and winnings add cash',()=>{const b={funding:'bonus',cashStakeCents:0,bonusStakeCents:500};const rows=[r('won',50000,b),r('lost',0,b)];const s=summarizeAccounting(rows);assert.equal(s.comparisonStake,0);assert.equal(s.comparisonNet,50000);assert.equal(s.comparisonRoi,null);assert.match(html(rows),/Free-bet face value \$10\.00; cash cost \$0\.00/);});
test('void, partial refund and cashout use their recorded return without odds recalculation',()=>{const s=summarizeAccounting([r('void',2500),r('refunded',1000),r('cashout',4000)]);assert.equal(s.comparisonReturn,7500);assert.equal(s.comparisonNet,0);assert.equal(s.wins,0);assert.equal(s.losses,0);});
test('unavailable final amounts are explicit, not silently zero-valued losses',()=>{const h=html([r('won',null)]);assert.match(h,/1 completed wager\(s\) have no usable return/);assert.match(h,/unknown returns are not counted as \$0/);assert.match(h,/<span>Net P\/L · tracked<\/span><strong>—/);});
test('archived and hypothetical records do not inflate P/L',()=>{const rows=[r('won',20000),{...r('won',999999),archived:true},r('won',999999,{scope:'research-or-hypothetical'})];assert.equal(summarizeAccounting(rows).comparisonReturn,20000);});
test('optional payout correction has one explicit Save and no mandatory acknowledgement',()=>{const s=readFileSync(new URL('../web/bet-log.js',import.meta.url),'utf8');assert.doesNotMatch(s,/name="confirmed"|elements\.confirmed/);assert.match(s,/Record payout \/ correction/);assert.match(s,/confirmed:true/);assert.match(s,/Save settlement/);});
test('batch payout entry preserves explicit selection and amount validation without redundant checkbox',()=>{const s=readFileSync(new URL('../web/reconciliation.js',import.meta.url),'utf8');assert.doesNotMatch(s,/data-confirm/);assert.match(s,/data-selected/);assert.match(s,/returned===''/);assert.match(s,/confirmed:true,records/);assert.match(s,/Record actual payouts \(optional\)/);});
