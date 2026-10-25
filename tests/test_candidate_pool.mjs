import test from 'node:test';
import assert from 'node:assert/strict';
import {aggregateCandidates,CORE_METRICS,ticketIdentity} from '../web/candidate-pool.mjs';
import {leg,game,board,poolOptions,now} from './parlay-fixtures.mjs';

test('all four categories and different stats for one player are retained',()=>{
 const boards=CORE_METRICS.map(metric=>board(metric,[leg(metric,{playerId:'same',metric})]));
 const pool=aggregateCandidates(boards,poolOptions);
 assert.deepEqual(new Set(pool.candidates.map(r=>r.metric)),new Set(CORE_METRICS));
 assert.equal(pool.complete,true);assert.equal(pool.ready,4);
});
test('identical contracts deduplicate, but alternative thresholds stay available to search',()=>{
 const row=leg('a'),copy={...row,id:'copy',american:150,checkedAt:new Date(now+1000).toISOString()};
 const pool=aggregateCandidates([board('PTS',[row,copy,leg('b',{playerId:'a',threshold:25})])],poolOptions);
 assert.equal(pool.candidates.length,2);assert.equal(pool.candidates.find(r=>r.threshold===20).american,150);
});
test('new unavailable observation cannot resurrect an older offered price',()=>{
 const row=leg('a'),removed={...row,offerUnavailable:true,checkedAt:new Date(now+1000).toISOString()};
 assert.equal(aggregateCandidates([board('PTS',[row,removed])],poolOptions).candidates.length,0);
});
test('unloaded, loading, failed and genuinely empty markets remain distinct',()=>{
 const pool=aggregateCandidates([board('PTS',[]),board('AST',[],{status:'loading'}),board('REB',[],{status:'error'})],poolOptions);
 assert.equal(pool.ready,1);assert.equal(pool.empty,1);assert.equal(pool.loading,1);assert.equal(pool.failed,1);assert.equal(pool.unknown,1);assert.equal(pool.complete,false);
 assert.equal(aggregateCandidates([],poolOptions).unknown,4);
});
test('stale, live, final, unavailable, incomplete-model and stale-model prices are not actionable',()=>{
 const invalid=[leg('stale',{priceStale:true}),leg('live',{gameStatus:2}),leg('final',{gameStatus:3}),leg('removed',{offerUnavailable:true}),
  leg('old',{checkedAt:new Date(now-16*60000).toISOString()}),leg('loading',{recommendation:{status:'loading'}}),leg('nba-stale',{recommendation:{eligible:false}})];
 assert.deepEqual(aggregateCandidates([board('PTS',invalid)],poolOptions).candidates,[]);
 const begun={...poolOptions,games:[game('g1',{status:2})]};
 assert.equal(aggregateCandidates([board('PTS',[leg('a')])],begun).candidates.length,0);
 assert.equal(aggregateCandidates([board('PTS',[leg('a')])],{...poolOptions,now:Date.parse('2026-10-23T00:00Z')}).candidates.length,0);
});
test('only selected book, season, competition and available slate games are aggregated',()=>{
 const rows=[board('PTS',[leg('yes')]),board('AST',[leg('other',{book:'bet365',metric:'AST'})],{book:'bet365'}),
  board('PTS',[leg('old')],{season:'2024-25'}),board('PTS',[leg('playoffs')],{seasonType:'Playoffs'}),board('PTS',[leg('yesterday',{gameId:'old'})],{game:game('old')})];
 assert.deepEqual(aggregateCandidates(rows,poolOptions).candidates.map(r=>r.id),['yes']);
});
test('probability, price and positive edge filters precede ranking',()=>{
 const rows=[leg('low-p',{recommendation:{estimatedHit:69}}),leg('tiny',{american:-600}),leg('no-edge',{recommendation:{edge:0}}),leg('valid')];
 assert.deepEqual(aggregateCandidates([board('PTS',rows)],poolOptions).candidates.map(r=>r.id),['valid']);
});
test('ticket identity is selection-order independent and includes book, stat and threshold',()=>{
 const a=leg('a'),b=leg('b');assert.equal(ticketIdentity([a,b]),ticketIdentity([b,a]));
 for(const change of [{book:'bet365'},{metric:'REB'},{threshold:25},{gameId:'g2'}])assert.notEqual(ticketIdentity([a]),ticketIdentity([{...a,...change}]));
});
test('repeated cached boards use the newest observation for the same market',()=>{
 const a=leg('a'),newer={...a,american:150,checkedAt:new Date(now+1000).toISOString()};
 const pool=aggregateCandidates([board('PTS',[a]),board('PTS',[newer])],poolOptions);
 assert.equal(pool.candidates.length,1);assert.equal(pool.candidates[0].american,150);
});
test('equal-timestamp duplicate observations resolve deterministically and conservatively',()=>{
 const row=leg('a'),removed={...row,offerUnavailable:true};
 const a=aggregateCandidates([board('PTS',[row,removed])],poolOptions),b=aggregateCandidates([board('PTS',[removed,row])],poolOptions);
 assert.deepEqual(a,b);assert.equal(a.candidates.length,0);
});
