import test from 'node:test';
import assert from 'node:assert/strict';
import {optimizeParlays,evaluateTicket} from '../web/parlay-optimizer.mjs';
import {estimateJointProbability} from '../web/joint-probability.mjs';
import {ticketIdentity,playerStatKey} from '../web/candidate-pool.mjs';
import {leg,now} from './parlay-fixtures.mjs';
const options={book:'fanduel',now,stake:25,returnGoal:90,legCount:2,minHit:70,minDecimal:1.2};
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-9,`${a} != ${b}`);

test('known joint, decimal product, boost on profit once, payout and expected profit',()=>{
 const legs=[leg('a'),leg('b',{american:150,recommendation:{estimatedHit:75}})];
 const t=evaluateTicket(legs,{...options,legGoal:2,boost:70});
 close(t.independentProbability,.8*.75);close(t.combinedDecimal,5);close(t.boostedDecimal,7.8);
 close(t.totalReturn,195);close(t.expectedProfit,.6*195-25);
 assert.equal(t.payoutSource,'hypothetical');assert.equal(t.joint.modelId,'independence-baseline-v1');
 assert.equal(t.joint.validationStatus,'unvalidated');assert.ok(t.warnings.some(w=>w.includes('No actual quote')));
});
test('bet365 retains full decimal precision',()=>{
 const t=evaluateTicket([leg('a',{book:'bet365',decimal:1.23456,american:-426})],{book:'bet365',legGoal:1,stake:25,returnGoal:30});
 close(t.combinedDecimal,1.23456);close(t.totalReturn,30.864);
});
test('actual quote applies only to an exact ticket, regardless of order',()=>{
 const a=leg('a'),b=leg('b'),base={...options,legGoal:2};
 const quote={legs:[b,a],american:500};
 const t=evaluateTicket([a,b],{...base,boost:70,actualQuote:quote});
 assert.equal(t.payoutSource,'quote');close(t.totalReturn,237.5);close(t.expectedProfit,.64*237.5-25);close(t.hypotheticalReturn,152.5);
 for(const legs of [[a],[a,{...b,threshold:25}],[a,{...b,book:'bet365'}]])assert.equal(evaluateTicket([a,b],{...base,actualQuote:{...quote,legs}}).payoutSource,'hypothetical');
});
test('exact counts from one through eight, even on same game',()=>{
 const candidates=Array.from({length:8},(_,i)=>leg(String(i)));
 for(let legCount=1;legCount<=8;legCount++){
  const result=optimizeParlays({...options,legCount,candidates,returnGoal:26});
  assert.equal(result.status,'goal-found');assert.ok(result.alternatives.length);
  for(const t of result.alternatives)assert.equal(t.legs.length,legCount);
 }
});
test('locked slip contracts are retained and refreshed from current candidates',()=>{
 const a=leg('a'),b=leg('b'),c=leg('c');
 const result=optimizeParlays({...options,candidates:[{...a,american:150},b,c],lockedLegs:[a]});
 for(const t of result.alternatives){assert.ok(t.legs.some(l=>l.id==='a'));assert.equal(t.legs.find(l=>l.id==='a').american,150);}
 const full=optimizeParlays({...options,candidates:[a,b],lockedLegs:[a,b]});assert.equal(full.search.evaluatedTickets,1);
});
test('duplicates and conflicting thresholds cannot coexist; different stats and games can',()=>{
 const a=leg('a'),higher=leg('higher',{playerId:'a',threshold:25}),other=leg('other',{playerId:'a',metric:'REB'}),nextGame=leg('next',{playerId:'a',gameId:'g2'});
 const result=optimizeParlays({...options,legCount:3,returnGoal:26,candidates:[a,{...a},higher,other,nextGame]});
 assert.ok(result.alternatives.length);
 for(const t of result.alternatives){assert.equal(new Set(t.legs.map(playerStatKey)).size,3);assert.ok(t.legs.some(l=>l.metric==='REB'));assert.ok(t.legs.some(l=>l.gameId==='g2'));}
 assert.throws(()=>optimizeParlays({...options,candidates:[a,higher],lockedLegs:[a,higher]}),/only one target/);
});
test('book, min-hit, price, edge, freshness and pregame constraints apply, including locks',()=>{
 const candidates=[leg('a'),leg('b'),leg('other',{book:'bet365'}),leg('low',{recommendation:{estimatedHit:69}}),leg('tiny',{american:-600}),leg('edge',{recommendation:{edge:0}}),leg('live',{gameStatus:2}),leg('old',{priceStale:true})];
 const r=optimizeParlays({...options,candidates});assert.equal(r.search.eligibleCandidates,2);
 assert.deepEqual(new Set(r.alternatives[0].legs.map(l=>l.id)),new Set(['a','b']));
 for(const l of candidates.slice(2))assert.throws(()=>optimizeParlays({...options,candidates,lockedLegs:[l]}));
});
test('separate objectives choose goal reliability, hypothetical profit and lower-bound heuristic',()=>{
 const candidates=[leg('safe',{american:-200,recommendation:{estimatedHit:95,lower:60}}),leg('reliable',{american:-100,recommendation:{estimatedHit:85,lower:84}}),leg('profit',{american:300,recommendation:{estimatedHit:75,lower:50}})];
 const r=optimizeParlays({...options,legCount:1,returnGoal:30,candidates});
 assert.equal(r.objectives.hitProbability[0].legs[0].id,'safe');
 assert.equal(r.objectives.hypotheticalExpectedProfit[0].legs[0].id,'profit');
 assert.equal(r.objectives.conservative[0].legs[0].id,'reliable');
 assert.ok(r.alternatives.length>=3);assert.ok(r.warnings.some(w=>w.includes('not a joint credible')));
});
test('no feasible goal reports shortfall without relaxing leg count or filters',()=>{
 const r=optimizeParlays({...options,candidates:[leg('a'),leg('b')],returnGoal:200});
 assert.equal(r.status,'goal-not-found');assert.equal(r.objectives.hitProbability.length,0);assert.equal(r.objectives.conservative.length,0);
 close(r.closest.shortfall,100);assert.equal(r.closest.legs.length,2);
 const empty=optimizeParlays({...options,candidates:[leg('a')]});assert.equal(empty.status,'insufficient-candidates');assert.equal(empty.closest,null);
});
test('deterministic bounded search returns distinct tickets independent of input order',()=>{
 const candidates=Array.from({length:60},(_,i)=>leg(String(i),{metric:i%2?'PTS':'REB',recommendation:{estimatedHit:70+i%20,lower:50+i%17}}));
 const config={...options,legCount:6,poolLimit:30,beamWidth:16,candidates};
 const a=optimizeParlays(config),b=optimizeParlays({...config,candidates:[...candidates].reverse()});
 assert.deepEqual(a,b);assert.equal(a.search.truncatedPool,true);assert.equal(a.search.approximate,true);
 assert.ok(a.search.expandedStates<=6*30*16+30);assert.ok(a.alternatives.length>1);
 assert.equal(new Set(a.alternatives.map(t=>t.id)).size,a.alternatives.length);
});
test('small exhaustive fixture matches independent brute force for all three objectives',()=>{
 const candidates=Array.from({length:6},(_,i)=>leg(String(i),{american:100+i*20,recommendation:{estimatedHit:75+i*3,lower:50+i*5}}));
 const all=[];for(let i=0;i<6;i++)for(let j=i+1;j<6;j++)all.push(evaluateTicket([candidates[i],candidates[j]],{...options,legGoal:2}));
 const r=optimizeParlays({...options,candidates,beamWidth:100});assert.equal(r.search.approximate,false);assert.equal(r.search.evaluatedTickets,15);
 const fields={hitProbability:'independentProbability',hypotheticalExpectedProfit:'hypotheticalExpectedProfit',conservative:'conservativeJointHeuristic'};
 for(const [objective,field] of Object.entries(fields)){
  const sorted=all.filter(t=>objective==='hypotheticalExpectedProfit'||t.targetMet).sort((a,b)=>b[field]-a[field]||a.id.localeCompare(b.id));
  assert.equal(r.objectives[objective][0].id,sorted[0].id);
 }
});
test('adding a low value leg can lower expected profit despite increasing payout',()=>{
 const a=leg('a'),b=leg('b',{american:-400,recommendation:{estimatedHit:70}});
 const one=evaluateTicket([a],{...options,legGoal:1}),two=evaluateTicket([a,b],{...options,legGoal:2});
 assert.ok(two.totalReturn>one.totalReturn);assert.ok(two.expectedProfit<one.expectedProfit);assert.ok(two.independentProbability<one.independentProbability);
});
test('joint interface exposes assumptions, validation and dependency warnings without adjustment',()=>{
 const a=leg('a'),b=leg('b',{playerId:'a',metric:'AST'}),joint=estimateJointProbability([a,b]);
 close(joint.probability,.64);assert.ok(joint.warnings.some(w=>w.includes('Same-game')));assert.ok(joint.warnings.some(w=>w.includes('same player')));assert.ok(joint.assumptions.length);
 const t=evaluateTicket([a,b],{...options,legGoal:2,jointEstimator:()=>({...joint,probability:.5,modelId:'future-test'})});close(t.expectedProfit,25);assert.equal(t.joint.modelId,'future-test');
});
test('invalid and missing inputs fail safely, without invented probabilities or prices',()=>{
 for(const changes of [{candidates:null},{book:'other'},{legCount:0},{legCount:9},{legCount:1.5},{stake:0},{returnGoal:20},{boost:-1},{poolLimit:0},{beamWidth:1},{minHit:NaN},{minDecimal:0},{lockedLegs:[leg('a'),leg('b'),leg('c')]}])
  assert.throws(()=>optimizeParlays({...options,candidates:[],...changes}));
 for(const changes of [{american:0},{recommendation:{estimatedHit:null}},{recommendation:{lower:null}},{recommendation:{lower:90,estimatedHit:80}}]){
  const bad=leg('bad',changes),r=optimizeParlays({...options,candidates:[bad]});assert.equal(r.alternatives.length,0);
 }
 assert.throws(()=>estimateJointProbability([]));assert.throws(()=>estimateJointProbability([leg('bad',{recommendation:{estimatedHit:101}})]));
 assert.equal(ticketIdentity([]),'[]');
});
