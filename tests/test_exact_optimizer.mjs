import test from 'node:test';import assert from 'node:assert/strict';
import {optimizeExact} from '../web/exact-optimizer.mjs';import {candidateDiagnostics,playerStatKey} from '../web/exact-candidates.mjs';import {evaluateTicket} from '../web/parlay-optimizer.mjs';
const now=Date.parse('2026-10-23T16:00:00Z');
function leg(i,p=80,d=1.5,extra={}){return {id:'leg-'+i,gameId:'0022600007',playerId:String(100+i),name:'Player '+i,team:'DEN',metric:'PTS',threshold:10,book:'fanduel',american:d>=2?Math.round((d-1)*100):-Math.round(100/(d-1)),startsAt:'2026-10-24T01:00:00Z',gameStatus:1,checkedAt:new Date(now).toISOString(),recommendation:{status:'ready',eligible:true,estimatedHit:p,lower:p-10,upper:99,edge:p-50,evidence:'Moderate',current:{hits:8,n:10},prior:{hits:16,n:20},priorGames:20,effectiveGames:30},...extra};}
const params={book:'fanduel',gameId:'0022600007',stake:25,returnGoal:100,legCount:3,minHit:0,minDecimal:1,positiveEdge:false,secondary:false,now};
function brute(rows,p){let best=null;const visit=(at,chosen)=>{if(chosen.length===p.legCount){if(new Set(chosen.map(playerStatKey)).size!==chosen.length)return;if(p.gameMode!=='multi-game'&&chosen.some(l=>l.gameId!==p.gameId))return;if((p.lockedLegs||[]).some(l=>!chosen.some(r=>r.id===l.id)))return;const t=evaluateTicket(chosen,{...p,legGoal:p.legCount});if(t.targetMet&&(!best||t.independentProbability>best.independentProbability+1e-15))best=t;return;}for(let i=at;i<rows.length;i++)visit(i+1,[...chosen,rows[i]]);};visit(0,[]);return best;}
test('exact search matches exhaustive enumeration over 120 deterministic constrained pools',()=>{let seed=7123;const random=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/2**32);for(let trial=0;trial<120;trial++){const rows=Array.from({length:10},(_,i)=>leg(i,62+Math.floor(random()*35),[1.25,1.5,2,3][Math.floor(random()*4)],{playerId:String(100+Math.floor(i/2)),metric:i%3?'PTS':'REB',threshold:i%2?15:10}));const p={...params,legCount:1+trial%4,boost:trial%2?70:0,returnGoal:40+trial%7*30,...(trial%5===0?{lockedLegs:[rows[0]]}:{})};const expected=brute(rows,p),actual=optimizeExact({...p,candidates:rows});assert.equal(!!actual.primary,!!expected,'trial '+trial);if(expected){assert.ok(Math.abs(actual.primary.independentProbability-expected.independentProbability)<1e-14,'probability '+trial);assert.equal(actual.primary.legs.length,p.legCount);assert.ok(actual.primary.totalReturn+1e-8>=p.returnGoal);assert.equal(actual.search.provenOptimal,true);}else assert.equal(actual.search.provenInfeasible,true);}});
test('production exact entry rejects the removed multi-game mode',()=>assert.throws(()=>optimizeExact({...params,candidates:[leg(1)],gameMode:'multi-game'}),/same-game parlays only/));
test('locked prices/probabilities come from latest eligible contract, not submitted fields',()=>{const rows=[leg(1),leg(2),leg(3),leg(4,99)];const r=optimizeExact({...params,candidates:rows,returnGoal:40,lockedLegs:[{...rows[0],american:9000,recommendation:{estimatedHit:100}}]});assert.equal(r.primary.legs.find(l=>l.id==='leg-1').american,rows[0].american);assert.throws(()=>optimizeExact({...params,candidates:rows,lockedLegs:[leg(22)]}),/locked contract/);assert.throws(()=>optimizeExact({...params,candidates:rows,lockedLegs:[rows[0],rows[0]]}),/conflicting/);});
test('diagnostics separate overlapping independent reasons from sequential funnel counts',()=>{const rows=[leg(1),leg(2,60,1.25),leg(3,90,2,{playerId:null}),leg(4,85,2,{priceStale:true}),leg(5,80,1.25,{recommendation:{...leg(5).recommendation,edge:-1}})];const r=candidateDiagnostics(rows,{book:'fanduel',minHit:70,minDecimal:1.4,now});assert.equal(r.candidates.length,1);assert.equal(r.diagnostics.funnel.valid,4);assert.equal(r.diagnostics.funnel.freshPregame,3);assert.ok(r.diagnostics.independentExclusions.oddsThreshold>=2);assert.ok(r.diagnostics.independentExclusions.hitThreshold>=1);assert.equal(r.diagnostics.compatibleGroups,1);});
test('newer suspended and invalid-priced observations do not resurrect old quotes; duplicate IDs counted',()=>{const a=leg(1),bad={...a,checkedAt:new Date(now+1000).toISOString(),american:5};const r=candidateDiagnostics([a,bad],{book:'fanduel',now});assert.equal(r.candidates.length,0);assert.equal(r.diagnostics.duplicateContracts,1);const suspended={...a,checkedAt:new Date(now+1000).toISOString(),offerUnavailable:true};assert.equal(candidateDiagnostics([a,suspended],{book:'fanduel',now}).candidates.length,0);});
test('zero, insufficient contracts, conflicting groups and impossible payout receive distinct statuses',()=>{assert.equal(optimizeExact({...params,candidates:[]}).status,'no-offers');assert.equal(optimizeExact({...params,candidates:[leg(1)]}).status,'insufficient-candidates');const rows=[leg(1),leg(2,80,1.5,{playerId:'101',threshold:15}),leg(3)];assert.equal(optimizeExact({...params,candidates:rows}).status,'insufficient-compatible-groups');assert.equal(optimizeExact({...params,candidates:[leg(1),leg(2),leg(3)],returnGoal:100000}).status,'payout-unreachable');});
test('limits return a feasible incumbent without false full-slate certification',()=>{const rows=Array.from({length:20},(_,i)=>leg(i,80+i/10,2));for(const options of[{maxNodes:1},{maxRuntimeMs:1,clock:(()=>{let t=0;return()=>++t;})()}]){const r=optimizeExact({...params,candidates:rows,...options});assert.ok(r.primary);assert.equal(r.search.provenOptimal,false);assert.equal(r.search.completion,options.maxNodes?'node-limit':'time-limit');assert.ok(r.search.scoreUpperBound+1e-14>=r.primary.independentProbability);}});
test('cap and partial coverage scope proof explicitly; unlimited pool is default',()=>{const rows=Array.from({length:8},(_,i)=>leg(i,80+i,2));for(const extra of[{poolLimit:4},{coverageComplete:false}]){const r=optimizeExact({...params,candidates:rows,...extra});assert.ok(r.primary);assert.equal(r.search.provenOptimal,false);assert.equal(r.search.provenOptimalWithinPool,true);assert.equal(r.search.approximate,true);}assert.equal(optimizeExact({...params,candidates:rows}).search.poolLimit,0);});
test('deterministic ties, payout boundaries, profit boost and bet365 exact decimals',()=>{const rows=[leg(1,80,2),leg(2,80,2),leg(3,80,2),leg(4,80,2)];const a=optimizeExact({...params,candidates:rows,returnGoal:200}),b=optimizeExact({...params,candidates:[...rows].reverse(),returnGoal:200});assert.equal(a.primary.id,b.primary.id);assert.equal(a.primary.totalReturn,200);assert.equal(optimizeExact({...params,candidates:rows,returnGoal:200.001}).primary,null);const boosted=optimizeExact({...params,candidates:rows,returnGoal:322.5,boost:70});assert.equal(boosted.primary.totalReturn,322.5);const bet=rows.map(r=>({...r,book:'bet365',decimal:2.004}));assert.equal(optimizeExact({...params,book:'bet365',candidates:bet,returnGoal:200}).primary.legs.length,3);});
test('pregame, identity, thresholds, min hit, odds and optional edge policy enforce constraints',()=>{const a=leg(1),bad=[{...a,gameStatus:2},{...a,startsAt:new Date(now).toISOString()},{...a,playerId:null},{...a,gameId:'bad'},{...a,threshold:0},{...a,recommendation:{...a.recommendation,eligible:false}}];for(const r of bad)assert.equal(candidateDiagnostics([r],{book:'fanduel',now}).candidates.length,0);const negative=leg(2,80,1.5,{recommendation:{...a.recommendation,edge:-1}});assert.equal(candidateDiagnostics([negative],{book:'fanduel',positiveEdge:false,now}).candidates.length,1);assert.equal(candidateDiagnostics([negative],{book:'fanduel',positiveEdge:true,now}).candidates.length,0);});

test('default same-game honors the selected matchup, even when another game or mixed ticket is better',()=>{
 const rows=[leg(1,99,2),leg(2,98,2),leg(3,71,2),leg(4,95,2,{gameId:'0022600008'}),leg(5,94,2,{gameId:'0022600008'}),leg(6,93,2,{gameId:'0022600008'})];
 const r=optimizeExact({...params,candidates:rows,returnGoal:200,positiveEdge:true,secondary:true,gameId:'0022600008'});
 assert.equal(r.gameMode,'same-game');assert.equal(r.search.gamesConsidered,1);assert.equal(r.search.provenOptimal,true);
 assert.ok(r.primary.legs.every(l=>l.gameId==='0022600008'));
 for(const t of [r.primary,...r.alternatives,...Object.values(r.objectives).flat()])assert.equal(new Set(t.legs.map(l=>l.gameId)).size,1);
 assert.throws(()=>optimizeExact({...params,candidates:rows,gameMode:'multi-game'}),/same-game parlays only/);
});
test('selected-game exhaustive oracle across 160 pools with locks, boosts and both scope modes',()=>{
 let seed=673;const random=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/2**32);
 for(let trial=0;trial<160;trial++){
  const rows=Array.from({length:14},(_,i)=>leg(i,62+Math.floor(random()*35),[1.25,1.5,2,3][Math.floor(random()*4)],{gameId:'002260000'+(i%3+1),playerId:String(100+Math.floor(i/2)),metric:i%2?'REB':'PTS'}));
  const p={...params,gameId:'002260000'+(trial%3+1),gameMode:'same-game',legCount:1+trial%4,boost:trial%2?70:0,returnGoal:50+trial%6*30,...(trial%5===0?{lockedLegs:[rows[trial%3]]}:{})};
  const expected=brute(rows,p),actual=optimizeExact({...p,candidates:rows});assert.equal(!!actual.primary,!!expected,'trial '+trial);
  if(expected){assert.ok(Math.abs(expected.independentProbability-actual.primary.independentProbability)<1e-14,'trial '+trial);assert.equal(actual.search.provenOptimal,true);}else assert.equal(actual.search.provenInfeasible,true);
 }
});
test('never fills an incomplete matchup with legs from other games or meets payout by mixing',()=>{
 const a=[leg(1,90,2),leg(2,90,2)],b=[leg(3,90,2,{gameId:'0022600008'}),leg(4,90,2,{gameId:'0022600008'})];
 const tooFew=optimizeExact({...params,candidates:[...a,...b]});assert.equal(tooFew.primary,null);assert.equal(tooFew.status,'insufficient-candidates');assert.equal(tooFew.search.provenInfeasible,true);
 const rows=[...a,leg(5,90,1.1),...b,leg(6,90,1.1,{gameId:'0022600008'})];
 assert.equal(optimizeExact({...params,candidates:rows,returnGoal:200}).status,'payout-unreachable');assert.throws(()=>optimizeExact({...params,candidates:rows,returnGoal:200,gameMode:'multi-game'}),/same-game parlays only/);
});
test('same-game locks pin the matchup and reject conflicting games; all-locked ticket works',()=>{
 const rows=[leg(1,71,2),leg(2,72,2),leg(3,73,2),leg(4,99,2,{gameId:'0022600008'})];
 const r=optimizeExact({...params,candidates:rows,lockedLegs:[rows[0]]});assert.ok(r.primary.legs.every(l=>l.gameId===rows[0].gameId));assert.equal(r.search.lockedGame,rows[0].gameId);
 assert.throws(()=>optimizeExact({...params,candidates:rows,lockedLegs:[rows[0],rows[3]]}),/selected matchup/);
 const full=optimizeExact({...params,candidates:rows,lockedLegs:rows.slice(0,3)});assert.equal(full.primary.legs.length,3);assert.equal(full.search.provenOptimal,true);
 assert.throws(()=>optimizeExact({...params,candidates:rows,gameMode:'anything'}),/same-game parlays only/);
});
test('single-game limits/caps retain feasible single-game incumbents with honest global bounds',()=>{
 const rows=Array.from({length:12},(_,i)=>leg(i,80+i,2,{gameId:i<6?'0022600007':'0022600008'}));
 for(const extra of [{maxNodes:1},{poolLimit:4},{coverageComplete:false}]){
  const r=optimizeExact({...params,candidates:rows,...extra});assert.ok(r.primary);assert.equal(new Set(r.primary.legs.map(l=>l.gameId)).size,1);assert.equal(r.search.provenOptimal,false);assert.ok(r.search.scoreUpperBound>=r.primary.independentProbability-1e-14);
 }
});

test('selected matchup is mandatory and a sparse selected game cannot borrow from a richer game',()=>{
 const rows=[leg(1,85,2),...Array.from({length:6},(_,i)=>leg(i+2,99,2,{gameId:'0022600008'}))];
 assert.throws(()=>optimizeExact({...params,gameId:'',candidates:rows}),/Select a matchup/);
 const r=optimizeExact({...params,candidates:rows});assert.equal(r.primary,null);assert.equal(r.diagnostics.eligible,1);assert.equal(r.search.gameId,params.gameId);
 assert.ok(optimizeExact({...params,gameId:'0022600008',candidates:rows}).primary);
});

test('a higher-probability ticket failing payout yields to a feasible alternative, and a boost changes the optimum',()=>{
 const rows=[leg(1,95,1.25),leg(2,94,1.25),leg(3,80,2)];
 const options={...params,legCount:2,returnGoal:50};
 const plain=optimizeExact({...options,candidates:rows}),boosted=optimizeExact({...options,candidates:rows,boost:100});
 assert.equal(plain.primary.id,brute(rows,options).id);assert.deepEqual(plain.primary.legs.map(l=>l.id),['leg-1','leg-3']);
 assert.deepEqual(boosted.primary.legs.map(l=>l.id),['leg-1','leg-2']);assert.ok(boosted.primary.independentProbability>plain.primary.independentProbability);
});
test('same-player different statistics and both teams can coexist, conflicting locks cannot',()=>{
 const rows=[leg(1,90,2),leg(2,89,2,{playerId:'101',metric:'AST'}),leg(3,88,2,{team:'OKC'}),leg(4,87,2,{playerId:'101',threshold:15})];
 const result=optimizeExact({...params,candidates:rows});assert.equal(result.primary.legs.length,3);assert.equal(new Set(result.primary.legs.map(l=>l.team)).size,2);
 assert.throws(()=>optimizeExact({...params,candidates:rows,lockedLegs:[rows[0],rows[3]]}),/conflicting/);
 assert.throws(()=>optimizeExact({...params,candidates:rows,lockedLegs:[{...rows[0],book:'bet365'}]}),/locked contract/);
});
test('the prior 160-state beam can miss a certified better solution even without its candidate cap',async()=>{
 const {pool,config}=await import('../reports/sgp-optimizer/benchmark.mjs');const {optimizeParlays}=await import('../web/parlay-optimizer.mjs');
 const rows=pool(40,2),o={...config,returnGoal:250},exact=optimizeExact({...o,candidates:rows}),beam=optimizeParlays({...o,candidates:rows,poolLimit:80,beamWidth:160});
 assert.equal(exact.search.provenOptimal,true);assert.equal(beam.search.truncatedPool,false);assert.ok(exact.primary.independentProbability>beam.objectives.hitProbability[0].independentProbability+1e-4);
});
test('generated-ticket boundary refuses mixed games, books, missing locks and conflicts',async()=>{
 const {assertSGP}=await import('../web/sgp-contracts.mjs');const rows=[leg(1),leg(2),leg(3)];
 assert.doesNotThrow(()=>assertSGP(rows,{...params,legCount:3}));
 for(const bad of [[...rows.slice(0,2),{...rows[2],gameId:'0022600008'}],[...rows.slice(0,2),{...rows[2],book:'bet365'}],[rows[0],rows[0],rows[2]]])assert.throws(()=>assertSGP(bad,params));
 assert.throws(()=>assertSGP(rows,{...params,lockedLegs:[leg(9)]}),/missing a locked/);
});
test('six, seven and eight-leg solutions also match small-pool exhaustive enumeration',()=>{
 const rows=Array.from({length:12},(_,i)=>leg(i,72+(i*7)%24,[1.25,1.5,2,3][i%4],{playerId:String(100+Math.floor(i/2)),metric:i%2?'AST':'PTS',threshold:i%2?4:10}));
 for(const legCount of [6,7,8])for(const boost of [0,70]){
  const o={...params,legCount,boost,returnGoal:600,lockedLegs:[rows[0]]},oracle=brute(rows,o),actual=optimizeExact({...o,candidates:rows});
  assert.equal(!!actual.primary,!!oracle);if(oracle)assert.ok(Math.abs(actual.primary.independentProbability-oracle.independentProbability)<1e-14);assert.equal(actual.search.completion,'exhausted');
 }
});
