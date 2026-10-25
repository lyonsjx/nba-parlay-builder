import test from 'node:test';
import assert from 'node:assert/strict';
import {betLogRequest} from '../web/bet-log-request.mjs';
import {quoteSnapshot} from '../web/sgp-pricing.mjs';
const legs=n=>Array.from({length:n},(_,i)=>({id:`0022600116:${i}:PTS:10`,gameId:'0022600116',playerId:String(i+1),name:`Player ${i+1}`,gameLabel:'AAA @ BBB',startsAt:'2026-10-25T23:00:00Z',metric:'PTS',threshold:10,american:-200,decimal:1.5,book:'bet365',recommendation:{evidence:'x'.repeat(20000)}}));
for(const n of [7,8])test(`${n} rich legs and exact quote fit the existing 64 KiB journal limit`,()=>{
 const rich=legs(n),quote=quoteSnapshot(rich,550,{stake:25,boost:30}),draft={legs:rich,stake:25,boostPercent:30,quotedAmerican:'+550',quoteObservation:{...quote,needsCheck:false},funding:'cash',bonusStakeReturned:false,requestId:'retry-id',allowDuplicate:true,duplicateOf:'reviewed-id'};
 const original=structuredClone(draft),r=betLogRequest(draft);
 assert.ok(Buffer.byteLength(JSON.stringify(draft))>65536);
 assert.ok(Buffer.byteLength(JSON.stringify(r))<6000);
 assert.deepEqual(draft,original);assert.equal(r.legs.length,n);
 assert.deepEqual(r.quoteObservation,{ticketId:quote.ticketId,book:'bet365',american:550,observedAt:quote.observedAt,sourceType:'user-observation',allLegsAccepted:true,needsCheck:false,terms:quote.terms});
 assert.equal(r.requestId,draft.requestId);assert.equal(r.allowDuplicate,true);assert.equal(r.duplicateOf,'reviewed-id');
 assert.equal(r.stake,25);assert.equal(r.boostPercent,30);assert.equal(r.quotedAmerican,'+550');
 assert.ok(r.legs.every(l=>l.decimal===1.5&&!Object.hasOwn(l,'recommendation')));
 assert.deepEqual(betLogRequest(r),r);
});
test('unquoted and bonus-funded tickets preserve their financial terms',()=>{
 const draft={legs:legs(1),stake:5,boostPercent:0,quotedAmerican:'',quoteObservation:null,funding:'bonus',bonusStakeReturned:false};
 const r=betLogRequest(draft);assert.equal(r.quoteObservation,null);assert.equal(r.stake,5);assert.equal(r.funding,'bonus');assert.equal(r.bonusStakeReturned,false);
});
