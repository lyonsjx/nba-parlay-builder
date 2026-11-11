import test from 'node:test';import assert from 'node:assert/strict';
import {optimizeExact} from '../web/exact-optimizer.mjs';import {candidateDiagnostics,playerStatKey} from '../web/exact-candidates.mjs';import {evaluateTicket} from '../web/parlay-optimizer.mjs';
const now=Date.parse('2026-10-23T16:00:00Z');
function leg(i,p=80,d=1.5,extra={}){return {id:'leg-'+i,gameId:'0022600007',playerId:String(100+i),name:'Player '+i,team:'DEN',metric:'PTS',threshold:10,book:'fanduel',american:d>=2?Math.round((d-1)*100):-Math.round(100/(d-1)),startsAt:'2026-10-24T01:00:00Z',gameStatus:1,checkedAt:new Date(now).toISOString(),recommendation:{status:'ready',eligible:true,estimatedHit:p,lower:p-10,edge:p-50,evidence:'Moderate'},...extra};}
const params={book:'fanduel',gameId:'0022600007',stake:25,returnGoal:100,legCount:3,minHit:0,minDecimal:1,positiveEdge:false,secondary:false,now};
function brute(rows,p){let best=null;const visit=(at,chosen)=>{if(chosen.length===p.legCount){if(new Set(chosen.map(playerStatKey)).size!==chosen.length)return;if(p.gameMode!=='multi-game'&&chosen.some(l=>l.gameId!==p.gameId))return;if((p.lockedLegs||[]).some(l=>!chosen.some(r=>r.id===l.id)))return;const t=evaluateTicket(chosen,{...p,legGoal:p.legCount});if(t.targetMet&&(!best||t.independentProbability>best.independentProbability+1e-15))best=t;return;}for(let i=at;i<rows.length;i++)visit(i+1,[...chosen,rows[i]]);};visit(0,[]);return best;}
test('exact search matches exhaustive enumeration over 120 deterministic constrained pools',()=>{let seed=7123;const random=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/2**32);for(let trial=0;trial<120;trial++){const rows=Array.from({length:10},(_,i)=>leg(i,62+Math.floor(random()*35),[1.25,1.5,2,3][Math.floor(random()*4)],{playerId:String(100+Math.floor(i/2)),metric:i%3?'PTS':'REB',threshold:i%2?15:10}));const p={...params,legCount:1+trial%4,boost:trial%2?70:0,returnGoal:40+trial%7*30,...(trial%5===0?{lockedLegs:[rows[0]]}:{})};const expected=brute(rows,p),actual=optimizeExact({...p,candidates:rows});assert.equal(!!actual.primary,!!expected,'trial '+trial);if(expected){assert.ok(Math.abs(actual.primary.independentProbability-expected.independentProbability)<1e-14,'probability '+trial);assert.equal(actual.primary.legs.length,p.legCount);assert.ok(actual.primary.totalReturn+1e-8>=p.returnGoal);assert.equal(actual.search.provenOptimal,true);}else assert.equal(actual.search.provenInfeasible,true);}});
test('explicit multi-game mode keeps different games compatible',()=>{const a=leg(1),b=leg(2,82,2,{playerId:a.playerId,metric:'AST'}),c=leg(3,83,2,{gameId:'0022600008',team:'OKC'});const r=optimizeExact({...params,candidates:[a,b,c],returnGoal:50,gameMode:'multi-game'});assert.equal(r.primary.legs.length,3);assert.equal(r.search.provenOptimal,true);});
test('locked prices/probabilities come from latest eligible contract, not submitted fields',()=>{const rows=[leg(1),leg(2),leg(3),leg(4,99)];const r=optimizeExact({...params,candidates:rows,returnGoal:40,lockedLegs:[{...rows[0],american:9000,recommendation:{estimatedHit:100}}]});assert.equal(r.primary.legs.find(l=>l.id==='leg-1').american,rows[0].american);assert.throws(()=>optimizeExact({...params,candidates:rows,lockedLegs:[leg(22)]}),/locked contract/);assert.throws(()=>optimizeExact({...params,candidates:rows,lockedLegs:[rows[0],rows[0]]}),/conflicting/);});
test('diagnostics separate overlapping independent reasons from sequential funnel counts',()=>{const rows=[leg(1),leg(2,60,1.25),leg(3,90,2,{playerId:null}),leg(4,85,2,{priceStale:true}),leg(5,80,1.25,{recommendation:{status:'ready',eligible:true,estimatedHit:80,lower:70,edge:-1}})];const r=candidateDiagnostics(rows,{book:'fanduel',minHit:70,minDecimal:1.4,now});assert.equal(r.candidates.length,1);assert.equal(r.diagnostics.funnel.valid,4);assert.equal(r.diagnostics.funnel.freshPregame,3);assert.ok(r.diagnostics.independentExclusions.oddsThreshold>=2);assert.ok(r.diagnostics.independentExclusions.hitThreshold>=1);assert.equal(r.diagnostics.compatibleGroups,1);});
test('newer suspended and invalid-priced observations do not resurrect old quotes; duplicate IDs counted',()=>{const a=leg(1),bad={...a,checkedAt:new Date(now+1000).toISOString(),american:5};const r=candidateDiagnostics([a,bad],{book:'fanduel',now});assert.equal(r.candidates.length,0);assert.equal(r.diagnostics.duplicateContracts,1);const suspended={...a,checkedAt:new Date(now+1000).toISOString(),offerUnavailable:true};assert.equal(candidateDiagnostics([a,suspended],{book:'fanduel',now}).candidates.length,0);});
test('zero, insufficient contracts, conflicting groups and impossible payout receive distinct statuses',()=>{assert.equal(optimizeExact({...params,candidates:[]}).status,'no-offers');assert.equal(optimizeExact({...params,candidates:[leg(1)]}).status,'insufficient-candidates');const rows=[leg(1),leg(2,80,1.5,{playerId:'101',threshold:15}),leg(3)];assert.equal(optimizeExact({...params,candidates:rows}).status,'insufficient-compatible-groups');assert.equal(optimizeExact({...params,candidates:[leg(1),leg(2),leg(3)],returnGoal:100000}).status,'payout-unreachable');});
test('limits return a feasible incumbent without false full-slate certification',()=>{const rows=Array.from({length:20},(_,i)=>leg(i,80+i/10,2));for(const options of[{maxNodes:1},{maxRuntimeMs:1,clock:(()=>{let t=0;return()=>++t;})()}]){const r=optimizeExact({...params,candidates:rows,...options});assert.ok(r.primary);assert.equal(r.search.provenOptimal,false);assert.equal(r.search.completion,options.maxNodes?'node-limit':'time-limit');assert.ok(r.search.probabilityUpperBound+1e-14>=r.primary.independentProbability);}});
test('cap and partial coverage scope proof explicitly; unlimited pool is default',()=>{const rows=Array.from({length:8},(_,i)=>leg(i,80+i,2));for(const extra of[{poolLimit:4},{coverageComplete:false}]){const r=optimizeExact({...params,candidates:rows,...extra});assert.ok(r.primary);assert.equal(r.search.provenOptimal,false);assert.equal(r.search.provenOptimalWithinPool,true);assert.equal(r.search.approximate,true);}assert.equal(optimizeExact({...params,candidates:rows}).search.poolLimit,0);});
test('deterministic ties, payout boundaries, profit boost and bet365 exact decimals',()=>{const rows=[leg(1,80,2),leg(2,80,2),leg(3,80,2),leg(4,80,2)];const a=optimizeExact({...params,candidates:rows,returnGoal:200}),b=optimizeExact({...params,candidates:[...rows].reverse(),returnGoal:200});assert.equal(a.primary.id,b.primary.id);assert.equal(a.primary.totalReturn,200);assert.equal(optimizeExact({...params,candidates:rows,returnGoal:200.001}).primary,null);const boosted=optimizeExact({...params,candidates:rows,returnGoal:322.5,boost:70});assert.equal(boosted.primary.totalReturn,322.5);const bet=rows.map(r=>({...r,book:'bet365',decimal:2.004}));assert.equal(optimizeExact({...params,book:'bet365',candidates:bet,returnGoal:200}).primary.legs.length,3);});
test('pregame, identity, thresholds, min hit, odds and optional edge policy enforce constraints',()=>{const a=leg(1),bad=[{...a,gameStatus:2},{...a,startsAt:new Date(now).toISOString()},{...a,playerId:null},{...a,gameId:'bad'},{...a,threshold:0},{...a,recommendation:{...a.recommendation,eligible:false}}];for(const r of bad)assert.equal(candidateDiagnostics([r],{book:'fanduel',now}).candidates.length,0);const negative=leg(2,80,1.5,{recommendation:{...a.recommendation,edge:-1}});assert.equal(candidateDiagnostics([negative],{book:'fanduel',positiveEdge:false,now}).candidates.length,1);assert.equal(candidateDiagnostics([negative],{book:'fanduel',positiveEdge:true,now}).candidates.length,0);});

test('default same-game honors the selected matchup, even when another game or mixed ticket is better',()=>{
 const rows=[leg(1,99,2),leg(2,98,2),leg(3,71,2),leg(4,95,2,{gameId:'0022600008'}),leg(5,94,2,{gameId:'0022600008'}),leg(6,93,2,{gameId:'0022600008'})];
 const r=optimizeExact({...params,candidates:rows,returnGoal:200,positiveEdge:true,secondary:true,gameId:'0022600008'});
 assert.equal(r.gameMode,'same-game');assert.equal(r.search.gamesConsidered,1);assert.equal(r.search.provenOptimal,true);
 assert.ok(r.primary.legs.every(l=>l.gameId==='0022600008'));
 for(const t of [r.primary,...r.alternatives,...Object.values(r.objectives).flat()])assert.equal(new Set(t.legs.map(l=>l.gameId)).size,1);
 const multi=optimizeExact({...params,candidates:rows,returnGoal:200,gameMode:'multi-game'});
 assert.ok(multi.primary.independentProbability>r.primary.independentProbability);assert.equal(new Set(multi.primary.legs.map(l=>l.gameId)).size,2);
});
test('selected-game exhaustive oracle across 160 pools with locks, boosts and both scope modes',()=>{
 let seed=673;const random=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/2**32);
 for(let trial=0;trial<160;trial++){
  const rows=Array.from({length:14},(_,i)=>leg(i,62+Math.floor(random()*35),[1.25,1.5,2,3][Math.floor(random()*4)],{gameId:'002260000'+(i%3+1),playerId:String(100+Math.floor(i/2)),metric:i%2?'REB':'PTS'}));
  const p={...params,gameId:'002260000'+(trial%3+1),gameMode:trial%4===0?'multi-game':'same-game',legCount:1+trial%4,boost:trial%2?70:0,returnGoal:50+trial%6*30,...(trial%5===0?{lockedLegs:[rows[trial%3]]}:{})};
  const expected=brute(rows,p),actual=optimizeExact({...p,candidates:rows});assert.equal(!!actual.primary,!!expected,'trial '+trial);
  if(expected){assert.ok(Math.abs(expected.independentProbability-actual.primary.independentProbability)<1e-14,'trial '+trial);assert.equal(actual.search.provenOptimal,true);}else assert.equal(actual.search.provenInfeasible,true);
 }
});
test('never fills an incomplete matchup with legs from other games or meets payout by mixing',()=>{
 const a=[leg(1,90,2),leg(2,90,2)],b=[leg(3,90,2,{gameId:'0022600008'}),leg(4,90,2,{gameId:'0022600008'})];
 const tooFew=optimizeExact({...params,candidates:[...a,...b]});assert.equal(tooFew.primary,null);assert.equal(tooFew.status,'insufficient-candidates');assert.equal(tooFew.search.provenInfeasible,true);
 const rows=[...a,leg(5,90,1.1),...b,leg(6,90,1.1,{gameId:'0022600008'})];
 assert.equal(optimizeExact({...params,candidates:rows,returnGoal:200}).status,'payout-unreachable');assert.ok(optimizeExact({...params,candidates:rows,returnGoal:200,gameMode:'multi-game'}).primary);
});
test('same-game locks pin the matchup and reject conflicting games; all-locked ticket works',()=>{
 const rows=[leg(1,71,2),leg(2,72,2),leg(3,73,2),leg(4,99,2,{gameId:'0022600008'})];
 const r=optimizeExact({...params,candidates:rows,lockedLegs:[rows[0]]});assert.ok(r.primary.legs.every(l=>l.gameId===rows[0].gameId));assert.equal(r.search.lockedGame,rows[0].gameId);
 assert.throws(()=>optimizeExact({...params,candidates:rows,lockedLegs:[rows[0],rows[3]]}),/selected matchup/);
 const full=optimizeExact({...params,candidates:rows,lockedLegs:rows.slice(0,3)});assert.equal(full.primary.legs.length,3);assert.equal(full.search.provenOptimal,true);
 assert.throws(()=>optimizeExact({...params,candidates:rows,gameMode:'anything'}),/parlay type/);
});
test('single-game limits/caps retain feasible single-game incumbents with honest global bounds',()=>{
 const rows=Array.from({length:12},(_,i)=>leg(i,80+i,2,{gameId:i<6?'0022600007':'0022600008'}));
 for(const extra of [{maxNodes:1},{poolLimit:4},{coverageComplete:false}]){
  const r=optimizeExact({...params,candidates:rows,...extra});assert.ok(r.primary);assert.equal(new Set(r.primary.legs.map(l=>l.gameId)).size,1);assert.equal(r.search.provenOptimal,false);assert.ok(r.search.probabilityUpperBound>=r.primary.independentProbability-1e-14);
 }
});

test('selected matchup is mandatory and a sparse selected game cannot borrow from a richer game',()=>{
 const rows=[leg(1,85,2),...Array.from({length:6},(_,i)=>leg(i+2,99,2,{gameId:'0022600008'}))];
 assert.throws(()=>optimizeExact({...params,gameId:'',candidates:rows}),/Select a matchup/);
 const r=optimizeExact({...params,candidates:rows});assert.equal(r.primary,null);assert.equal(r.diagnostics.eligible,1);assert.equal(r.search.gameId,params.gameId);
 assert.ok(optimizeExact({...params,gameId:'0022600008',candidates:rows}).primary);
});
