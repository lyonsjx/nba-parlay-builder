import test from 'node:test';import assert from 'node:assert/strict';
import {runCase,independentTicket,exhaustiveAudit,independentDecimal,strictDominates} from '../quality_audit.mjs';
import {prepare} from '../web/automatic-optimizer.mjs';
import {optimizeFrontier} from '../web/lab-frontier.mjs';
import {pricingFor} from '../web/lab-pricing.mjs';
import {quoteSnapshot} from '../web/sgp-pricing.mjs';
import {ticketIdentity} from '../web/candidate-pool.mjs';
const now=Date.parse('2026-10-24T18:00:00Z'),settings={book:'bet365',gameId:'0022600106',now,maxRuntimeMs:30000,clock:()=>0,stake:25,returnGoal:200,targetStrength:.75,minimumReturn:100,preferredHit:80,minLegs:3,maxLegs:8,hardMinHit:null,boost:0,funding:'cash'};
function row(i,p=.8,d=1.5,extra={}){return {id:'synthetic-'+i,book:settings.book,gameId:settings.gameId,playerId:String(100+i),name:'Synthetic '+i,metric:'PTS',threshold:15,decimal:d,american:Math.round(d>=2?(d-1)*100:-100/(d-1)),gameStatus:1,startsAt:'2026-10-25T00:00:00Z',checkedAt:new Date(now).toISOString(),recommendation:{status:'ready',eligible:true,estimatedHit:p*100,lower:p*80,current:{n:2,hits:2},prior:{n:40,hits:32},priorGames:20,effectiveGames:22},...extra};}
for(let seed=1;seed<=8;seed++)test('independent exhaustive threshold/money/compatibility oracle '+seed,()=>{
 let x=seed;const random=()=>((x=Math.imul(x,1664525)+1013904223>>>0)/2**32);
 const rows=Array.from({length:10},(_,i)=>{const d=1.1+Math.round(random()*200)/100;return row(i,.4+random()*.59,d,{playerId:String(100+Math.floor(i/2)),metric:i%2?'REB':'PTS'});});
 const r=runCase(rows,settings,true);assert.equal(r.search.proven,true);assert.deepEqual(r.thresholdFailures,[]);assert.equal(r.exhaustive.compatibilityDisagreements,0);assert.equal(r.dominators.length,0);assert.ok(r.tickets.every(t=>t.allChecks));
});
test('mean individual penalty rewards negligible extra payout: pinned mechanism, no production fix',()=>{
 const rows=[row(0,.7,2),row(1,.7,2),row(2,.7,2.249),row(3,.999,1.001)],r=runCase(rows,settings,true);
 const base=independentTicket(rows.slice(0,3),prepare(rows,settings).c),padded=r.primary;
 assert.equal(padded.legCount,4);assert.equal(r.exhaustive.oracle.id,padded.id);
 assert.ok(padded.probability<base.probability);assert.ok(padded.logScore>base.logScore);
 assert.ok(padded.returned-base.returned<.23);assert.ok(base.returned>settings.returnGoal);
});
test('unlimited time still does not certify a global Balanced optimum',()=>{
 // Deterministic engineering counterexample: raw-probability thresholds omit utility maxima.
 let seed=811;const random=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/2**32);
 let found=false;
 for(let s=0;s<20&&!found;s++){
  const rows=Array.from({length:10},(_,i)=>row(i,.45+random()*.5,1.1+Math.round(random()*180)/100));
  const r=runCase(rows,settings,true);if(r.utilityLogGap>1e-8){found=true;assert.equal(r.search.proven,true);assert.equal(r.search.balancedProvenOptimal,false);assert.deepEqual(r.thresholdFailures,[]);}
 }
 assert.ok(found,'Finite-threshold utility gap should remain observable');
});
test('cash, free-bet, boost and cap math independently recompute',()=>{
 const legs=[row(0,.8,2),row(1,.8,2),row(2,.8,2.1875)];
 const terms=prepare(legs,{...settings,boost:30,promotionVerified:true}).c;
 assert.ok(Math.abs(independentTicket(legs,terms).returned-276.875)<1e-9);
 assert.ok(Math.abs(runCase(legs,terms).primary.returned-276.875)<1e-9);
 const bonus=prepare(legs,{...settings,funding:'bonus',stake:5}).c;assert.equal(independentTicket(legs,bonus).returned,38.75);
 const promotion={book:settings.book,status:'available',confirmed:true,maxStake:25,minLegs:3,maxLegs:8,minOdds:2,markets:['PTS'],bonusCap:10};
 const capped=prepare(legs,{...settings,boost:70,promotionVerified:true,promotion}).c;assert.equal(independentTicket(legs,capped).returned,228.75);assert.equal(runCase(legs,capped).primary.returned,228.75);
});
test('scope, freshness, model flags and withdrawn offers remain enforced',()=>{
 const rows=Array.from({length:6},(_,i)=>row(i));
 const extras=[row(20,.9,2,{book:'fanduel'}),row(21,.9,2,{gameId:'0022609999'}),row(22,.9,2,{checkedAt:new Date(now-901000).toISOString()}),row(23,.9,2,{gameStatus:2}),row(24,.9,2,{recommendation:{status:'error',eligible:false,estimatedHit:90}}),{...rows[0],checkedAt:new Date(now+1).toISOString(),offerUnavailable:true}];
 const r=runCase([...rows,...extras],settings,true);assert.equal(r.diagnostics.eligible,5);assert.ok(r.tickets.every(t=>t.allChecks));assert.ok(r.tickets.every(t=>t.legs.every(l=>!l.key.includes('"100"'))));
});
test('thin evidence and below-preferred estimates are allowed by current Lab, explicitly documented',()=>{
 const rows=[0,1,2].map(i=>row(i,.65,2,{recommendation:{status:'ready',eligible:true,estimatedHit:65,lower:20,current:{n:1,hits:1},prior:{n:0,hits:0},priorGames:0,effectiveGames:1}}));
 const r=runCase(rows,settings);assert.equal(r.primary.unsupported,3);assert.equal(r.primary.belowPreferred,3);assert.equal(runCase(rows,{...settings,hardMinHit:70}).primary,null);
});
test('logical implication and fresh exact rejection are distinct from correlation',()=>{
 const rows=[row(0,.8,2,{metric:'FG3M',threshold:5}),row(1,.8,2,{playerId:'100',threshold:10}),row(2),row(3),row(4)];
 const r=runCase(rows,settings,true);assert.equal(r.exhaustive.compatibilityDisagreements,0);assert.ok(r.tickets.every(t=>!(t.legs.some(l=>l.metric==='FG3M')&&t.legs.some(l=>l.key.includes('PTS')&&l.name==='Synthetic 1'))));
 const legs=rows.slice(2),evidence=[{id:'reject',book:settings.book,status:'rejected',scope:'ticket',sourceType:'user-observation',ticketId:ticketIdentity(legs),legs,observedAt:new Date(now).toISOString()}];
 const blocked=runCase(legs,{...settings,evidence},true);assert.equal(blocked.primary,null);
});
test('exact quotes affect displayed money but never transfer to another selection',()=>{
 const rows=[row(0),row(1),row(2),row(3)],r=optimizeFrontier(rows,settings),t=r.primary;
 const terms=prepare(rows,settings).c,quote=quoteSnapshot(t.legs,300,terms,{observedAt:new Date(now).toISOString()});
 const evidence=[{id:'quote',book:settings.book,status:'accepted',scope:'ticket',sourceType:'user-observation',ticketId:t.id,legs:t.legs,observedAt:quote.observedAt,quote}];
 assert.equal(optimizeFrontier(rows,{...settings,evidence}).primary.id,t.id);assert.equal(pricingFor(t,terms,evidence,now).returned,100);
 assert.equal(pricingFor({...t,legs:t.legs.slice(1)},terms,evidence,now).valid,false);
});
test('independent oracle bounds work and distinguishes real dominance',()=>{
 assert.throws(()=>exhaustiveAudit(Array.from({length:21},(_,i)=>row(i)),settings),/row limit/);
 assert.throws(()=>independentDecimal(row(1,.8,2,{american:-200})),/Inconsistent/);
 assert.equal(strictDominates({probability:.6,returned:210},{probability:.5,returned:200}),true);
 assert.equal(strictDominates({probability:.4,returned:210},{probability:.5,returned:200}),false);
});
