import test from 'node:test';
import assert from 'node:assert/strict';
import {rankLegs,candidateKind} from '../web/leg-rankings.mjs';

const now=Date.parse('2026-10-22T18:00:00Z');
function leg(id,changes={}){
 const recommendation={status:'ready',eligible:true,estimatedHit:80,edge:20,conservativeROI:10,estimatedROI:30,tier:'Review',...changes.recommendation};
 return {id,book:'fanduel',name:id,playerId:id,gameId:'g',metric:'PTS',threshold:20,american:100,decimal:2,
  checkedAt:new Date(now).toISOString(),startsAt:'2026-10-22T23:00:00Z',gameStatus:1,...changes,recommendation};
}

test('ranking uses estimated return at the lower bound, with mean return as tie-breaker',()=>{
 const highHit=leg('high-hit',{season:{pct:100},recommendation:{estimatedHit:99,conservativeROI:2,estimatedROI:8}});
 const value=leg('value',{season:{pct:60},recommendation:{estimatedHit:75,conservativeROI:15}});
 const tied=leg('tied',{recommendation:{conservativeROI:15,estimatedROI:40}});
 assert.deepEqual(rankLegs([highHit,value,tied],{now}).map(r=>r.id),['tied','value','high-hit']);
});

test('minimum estimate and target filters do not use the selected historical season',()=>{
 const lower=leg('a',{season:{pct:100},recommendation:{estimatedHit:69}});
 const higher=leg('b',{season:{pct:10},threshold:25,recommendation:{estimatedHit:80}});
 assert.deepEqual(rankLegs([lower,higher],{now}).map(r=>r.id),['b']);
 assert.deepEqual(rankLegs([lower,higher],{now,target:20}),[]);
});

test('one best target per player, game and stat; separate stats and games remain distinct',()=>{
 const a=leg('a',{playerId:'p'}),b=leg('b',{playerId:'p',threshold:25,recommendation:{conservativeROI:20}});
 const otherGame=leg('c',{playerId:'p',gameId:'g2'}),otherStat=leg('d',{playerId:'p',metric:'AST',threshold:4});
 assert.deepEqual(rankLegs([a,b,otherGame,otherStat],{now}).map(r=>r.id),['b','c','d']);
});

test('missing or stale NBA data, nonpositive margins and invalid prices are excluded',()=>{
 const rows=[leg('missing',{recommendation:{status:'unavailable',estimatedHit:null}}),
  leg('stale-data',{recommendation:{status:'stale'}}),leg('bad-price',{american:0}),
  leg('negative',{recommendation:{edge:-1}}),leg('zero',{recommendation:{edge:0}})];
 assert.deepEqual(rankLegs(rows,{now}),[]);
});

test('started games and old/suspended quotes remain references below fresh pregame suggestions',()=>{
 const fresh=leg('fresh',{recommendation:{conservativeROI:1}});
 const live=leg('live',{gameStatus:2,recommendation:{conservativeROI:100}});
 const old=leg('old',{checkedAt:'2026-10-22T16:00:00Z'});
 const suspended=leg('suspended',{offerUnavailable:true});
 for(const row of [live,old,suspended])assert.equal(candidateKind(row,now),'reference');
 assert.equal(candidateKind(fresh,now),'ranked');
 assert.equal(rankLegs([live,old,suspended,fresh],{now})[0].id,'fresh');
 // Elapsed time alone expires a card even without another API response.
 assert.equal(candidateKind(fresh,now+16*60000),'reference');
});

test('ranked output respects the card limit without changing source rows',()=>{
 const rows=Array.from({length:12},(_,i)=>leg(String(i)));
 const before=JSON.stringify(rows);
 assert.equal(rankLegs(rows,{now,limit:3}).length,3);
 assert.equal(JSON.stringify(rows),before);
});

test('tiny-return favorites are excluded before choosing a more useful target for the player',()=>{
 const low=leg('seven',{playerId:'p',metric:'REB',threshold:7,american:-2500,decimal:1.04,recommendation:{estimatedHit:98,conservativeROI:-1}});
 const useful=leg('ten',{playerId:'p',metric:'REB',threshold:10,american:-400,decimal:1.25,recommendation:{estimatedHit:85,conservativeROI:-10}});
 assert.deepEqual(rankLegs([low,useful],{now}).map(r=>r.id),['ten']);
 assert.deepEqual(rankLegs([low,useful],{now,minDecimal:1}).map(r=>r.id),['seven']);
});

test('exact -500 cutoff uses the real decimal price and permits better prices',()=>{
 const cutoff=leg('cutoff',{american:-500,decimal:1.2});
 const worse=leg('worse',{american:-501,decimal:1+100/501});
 const better=leg('better',{american:-400,decimal:1.25});
 assert.deepEqual(rankLegs([cutoff,worse,better],{now}).map(r=>r.id),['better','cutoff']);
 const precise=leg('precise',{book:'bet365',american:-500,decimal:1.199999});
 assert.deepEqual(rankLegs([precise],{now}),[]);
});

test('goal balance favors a useful payout at similar probability and caps excess payout credit',()=>{
 const small=leg('small',{playerId:'p',threshold:15,american:-400,decimal:1.25,recommendation:{estimatedHit:88}});
 const useful=leg('useful',{playerId:'p',threshold:20,american:-220,decimal:1+100/220,recommendation:{estimatedHit:84}});
 const stretch=leg('stretch',{playerId:'p',threshold:25,american:100,decimal:2,recommendation:{estimatedHit:72}});
 assert.deepEqual(rankLegs([small,useful,stretch],{now,payoutPace:Math.SQRT2}).map(r=>r.id),['useful']);
});

test('a higher milestone still needs a positive model edge, even when its payout is useful',()=>{
 const row=leg('jokic-ten',{american:-400,decimal:1.25,recommendation:{estimatedHit:73.5,edge:-6.5}});
 assert.deepEqual(rankLegs([row],{now,payoutPace:Math.SQRT2}),[]);
});
