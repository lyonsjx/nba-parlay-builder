import test from 'node:test';
import assert from 'node:assert/strict';
import {timingContext,sweatView,sweatMarkup,sweatPlaceholder,createTimingReader} from '../web/market-sweat.mjs';
const row={id:'game:123:PTS:10',playerId:'123',metric:'PTS',threshold:10,name:'Synthetic Player',startsAt:'2026-10-27T01:00:00Z'},context=timingContext(row);
const profile=(score=60)=>({threshold:10,n:20,hits:15,sweat:{score,n:20,hits:15,dates:20,conditionalOnSuccess:true,experimental:true,gameDateBootstrap95:score==null?null:[score,score]},medianCompletionMinutesConditionalOnHit:28,checkpointRatesAllEligible:{'End Q3':.6}});
const response=(r=profile())=>({version:'time-to-milestone-descriptive-v2',historicalOnly:true,probabilityModelActive:false,playerId:'123',metric:'PTS',cutoff:'2026-10-26',profiles:[r]});
test('timing request uses verified identity, exact stat and Eastern game-date cutoff',()=>{
 assert.equal(context.cutoff,'2026-10-26');assert.equal(new URL(context.url,'http://local').searchParams.get('player'),'123');
 for(const change of [{playerId:null},{playerId:'name'},{metric:'PRA'},{startsAt:null},{startsAt:'invalid'}])assert.equal(timingContext({...row,...change}),null);
 assert.notEqual(timingContext({...row,startsAt:'2026-10-28T01:00:00Z'}).url,context.url);
});
test('display preserves real zero and 100; missing timing never becomes zero',()=>{
 for(const score of [0,60.4,100]){const v=sweatView(response(profile(score)),context,10);assert.equal(v.score,score);assert.match(sweatMarkup(v),/Hit 15\/20/);assert.match(sweatMarkup(v),new RegExp(`<b>${Math.round(score)}</b>`));}
 const v=sweatView(response(profile(null)),context,10);assert.equal(v.score,null);assert.match(sweatMarkup(v),/Low sample/);assert.doesNotMatch(sweatMarkup(v),/width:0/);
 assert.match(sweatMarkup(sweatView(response(),context,20)),/No timing/);
});
test('wrong entities, dates, predictive data, invalid support and malformed uncertainty fail closed',()=>{
 for(const change of [{playerId:'456'},{metric:'REB'},{cutoff:'2026-10-27'},{historicalOnly:false},{probabilityModelActive:true},{version:'unknown'}])assert.throws(()=>sweatView({...response(),...change},context,10));
 for(const change of [{score:NaN},{score:101},{dates:9},{dates:21},{n:19},{hits:2},{conditionalOnSuccess:false},{gameDateBootstrap95:[70,50]},{gameDateBootstrap95:[null,90]}]){const p=profile();p.sweat={...p.sweat,...change};assert.throws(()=>sweatView(response(p),context,10));}
 assert.equal(sweatView(response({...profile(),threshold:20}),context,10).score,null);
});
test('untrusted names are escaped and score buttons never act as price selections',()=>{
 const html=sweatPlaceholder({...row,name:'<script>unsafe</script>'});assert.match(html,/&lt;script&gt;/);assert.doesNotMatch(html,/data-point=|<script>/);assert.match(html,/aria-haspopup="dialog"/);
});
const flush=()=>new Promise(r=>setImmediate(r));
test('all thresholds share one read; one request at a time; completed data expires',async()=>{
 const pending=[],calls=[];let now=0;
 const reader=createTimingReader(url=>{calls.push(url);return new Promise(resolve=>pending.push(resolve));},{clock:()=>now});
 const a=reader.read('a'),same=reader.read('a'),b=reader.read('b');assert.equal(a,same);await flush();assert.deepEqual(calls,['a']);
 pending.shift()({value:'A'});await a;await flush();assert.deepEqual(calls,['a','b']);pending.shift()({value:'B'});await b;
 assert.deepEqual(await reader.read('a'),{value:'A'});assert.equal(calls.length,2);
 now=60001;const again=reader.read('a');await flush();assert.equal(calls.length,3);pending.shift()({value:'new'});assert.deepEqual(await again,{value:'new'});
});
test('queued obsolete views do not fetch; a new visible subscriber keeps shared work useful',async()=>{
 const calls=[],pending=[];const reader=createTimingReader(url=>{calls.push(url);return new Promise(resolve=>pending.push(resolve));});
 const a=reader.read('a'),old=reader.read('old',()=>false);const rejected=assert.rejects(old,{name:'AbortError'});
 const shared=reader.read('shared',()=>false),newVisible=reader.read('shared',()=>true);await flush();pending.shift()({});await a;await flush();assert.deepEqual(calls,['a','shared']);pending.shift()({});await Promise.all([shared,newVisible,rejected]);
});
test('failed reads are retryable without poisoning the cache',async()=>{
 let n=0;const reader=createTimingReader(async()=>{if(!n++)throw Error('offline');return {ok:true};});
 await assert.rejects(reader.read('a'),/offline/);assert.deepEqual(await reader.read('a'),{ok:true});assert.equal(n,2);
});
