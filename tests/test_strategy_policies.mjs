import test from 'node:test';import assert from 'node:assert/strict';
import {STRATEGIES,simulateCase,chooseTicket} from '../strategy_policies.mjs';
const cutoff='2025-01-03T18:00:00Z',tip='2025-01-03T23:00:00Z';
const row=i=>({id:'p'+i,gameId:'0022400100',book:'fanduel',playerId:String(100+i),name:'Synthetic '+i,metric:['PTS','REB','AST','FG3M'][i%4],threshold:i%4===3?1:10,american:-150,decimal:1+100/150,startsAt:tip,checkedAt:cutoff,gameStatus:1,recommendation:{status:'ready',eligible:true,asOfDate:'2025-01-03',estimatedHit:80,lower:60,current:{n:2,hits:2},prior:{n:40,hits:32},priorGames:20,effectiveGames:22}});
const c={id:'case',inputHash:'synthetic',slate:'2025-01-03',book:'fanduel',gameId:'0022400100',informationCutoff:cutoff,rows:Array.from({length:9},(_,i)=>row(i))};
test('all nine strategies are explicit, scoped and fixed-stake',()=>{
 assert.equal(STRATEGIES.length,9);const r=simulateCase(c,{workChecks:64});assert.equal(r.length,9);
 for(const x of r){assert.equal(x.stake,25);assert.equal(x.boost,0);assert.ok(x.selected.every(l=>l.book===c.book&&l.gameId===c.gameId));assert.equal(x.completeTicketOutcome,null);assert.equal(x.actualQuote,null);if(x.selected.length)assert.ok(x.selected.length>=3&&x.selected.length<=8);}
 assert.equal(r.find(x=>x.policyId==='fixed-six').legCount,6);assert.equal(r.find(x=>x.policyId==='floor-90').selected.length,0);
});
test('a deterministic work budget reproduces contracts and probabilities',()=>{
 const a=simulateCase(c,{workChecks:16}),b=simulateCase(c,{workChecks:16});assert.deepEqual(a.map(x=>[x.policyId,x.selectionIdentity,x.estimatedProbability,x.hypotheticalPayout]),b.map(x=>[x.policyId,x.selectionIdentity,x.estimatedProbability,x.hypotheticalPayout]));
 assert.ok(a.every(x=>x.search.deterministicWorkChecks===16));
});
test('outcomes and future information cannot enter generation',()=>{
 for(const bad of [{...c,outcome:1},{...c,rows:[{...row(0),settlement:{outcome:1}}]},{...c,rows:[{...row(0),book:'bet365'}]},{...c,rows:[{...row(0),gameId:'0022409999'}]},{...c,rows:[{...row(0),checkedAt:'2025-01-03T19:00:00Z'}]}])assert.throws(()=>simulateCase(bad));
});
test('higher-probability and higher-payout requirements are not silently relaxed',()=>{
 const t=(id,p,returned)=>({id,probability:p,returned}),r={primary:t('a',.8,90),alternatives:[t('b',.5,200),t('c',.2,400),t('d',.09,800)]};
 assert.equal(chooseTicket(r,STRATEGIES.find(x=>x.id==='higher-probability')).id,'b');assert.equal(chooseTicket(r,STRATEGIES.find(x=>x.id==='higher-payout')).id,'c');
 assert.equal(chooseTicket({primary:r.primary,alternatives:[]},STRATEGIES[2]),null);
});
test('non-numeric work allowances are rejected',()=>{for(const k of [0,1,1.5,NaN,20000])assert.throws(()=>simulateCase(c,{workChecks:k}));});
test('strict floors, soft targets and sampled-frontier proof stay distinct',()=>{
 const r=simulateCase(c,{workChecks:64});assert.equal(r.find(x=>x.policyId==='target-100').returnGoal,100);assert.equal(r.find(x=>x.policyId==='target-400').returnGoal,400);assert.ok(r.every(x=>x.balancedProvenOptimal===false&&x.frontierComplete===false));assert.ok(r.find(x=>x.policyId==='higher-probability').sharedSearchReused);
});
