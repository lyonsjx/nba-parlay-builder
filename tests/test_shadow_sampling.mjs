import test from 'node:test';
import assert from 'node:assert/strict';
import {optimizeParlays} from '../web/parlay-optimizer.mjs';
import {collectionTickets} from '../web/shadow-client.js';
import {leg,now} from './parlay-fixtures.mjs';
const input={book:'fanduel',now,legCount:3,candidates:Array.from({length:16},(_,i)=>leg(String(i),{gameId:'game'+i%3,american:-150-i*5,recommendation:{estimatedHit:80+i/2,lower:65+i/2}}))};
test('Research sampling leaves every production result and objective byte-identical',()=>{
 const before=optimizeParlays(input),{researchSample,sampling,...after}=optimizeParlays({...input,researchSampleLimit:7});
 assert.deepEqual(after,before);assert.equal(researchSample.length,7);assert.equal(sampling.cap,7);
 for(const ticket of researchSample){assert.equal(ticket.legs.length,3);assert.ok(!before.alternatives.some(t=>t.id===ticket.id));}
});
test('Research sample is deterministic and contains no intermediate or repeated states',()=>{
 const a=optimizeParlays({...input,researchSampleLimit:12}),b=optimizeParlays({...input,candidates:[...input.candidates].reverse(),researchSampleLimit:12});
 assert.deepEqual(a.researchSample,b.researchSample);assert.equal(new Set(a.researchSample.map(t=>t.id)).size,a.researchSample.length);
 assert.ok(a.researchSample.every(t=>t.legs.length===input.legCount));
});
test('Archive membership preserves displayed/objective overlap and only samples additional tickets',()=>{
 const result=optimizeParlays({...input,researchSampleLimit:5}),tickets=collectionTickets(result);
 assert.equal(tickets.filter(t=>t.groups.includes('sample')).length,5);
 assert.equal(tickets.filter(t=>t.groups.includes('displayed')).length,result.alternatives.length);
 const winner=tickets.find(t=>t.groups.includes('objective'));
 assert.ok(winner.groups.includes('displayed'));assert.ok(winner.objectives.length);assert.equal(winner.legs[0].recommendation.version,undefined);
 assert.ok(tickets.every(t=>t.legs.length===3));
});
test('Zero cap disables research samples without changing existing output shape',()=>{
 assert.deepEqual(optimizeParlays({...input,researchSampleLimit:0}),optimizeParlays(input));
 assert.throws(()=>optimizeParlays({...input,researchSampleLimit:101}),/Research sample limit/);
});

test('Archive failures and daily-cap exclusions are visible without throwing into the Lab',async()=>{
 const {setupShadow}=await import('../web/shadow-client.js');
 const savedDoc=globalThis.document,savedFetch=globalThis.fetch;
 const status={textContent:'',classList:{toggle(){}}};globalThis.document={getElementById:()=>status};
 try{
  globalThis.fetch=async()=>{throw new Error('disk unavailable');};
  const client=setupShadow({getState:()=>({book:'fanduel'}),getSlip:()=>({quoted:'',legs:[]})});
  const result=optimizeParlays({...input,researchSampleLimit:1});
  globalThis.fetch=async()=>{throw new Error('disk unavailable');};
  await client.archiveResearch({result,params:input,research:{contextId:'test'}});
  assert.match(status.textContent,/not confirmed saved.*disk unavailable/);
  globalThis.fetch=async()=>({ok:true,json:async()=>({stored:0,duplicates:0,eligible:0,unavailableDependency:0,warnings:['Daily archive cap reached']})});
  await client.archiveResearch({result,params:input,research:{contextId:'test'}});
  assert.match(status.textContent,/Daily archive cap reached/);
 }finally{globalThis.document=savedDoc;globalThis.fetch=savedFetch;}
});
