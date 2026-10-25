import test from 'node:test';
import assert from 'node:assert/strict';
import {scanMarkets} from '../web/scan-markets.mjs';
import {game} from './parlay-fixtures.mjs';

test('all four categories across games share a maximum of two workers and no forced refresh',async()=>{
 let active=0,max=0;const seen=[],progress=[];
 const result=await scanMarkets({games:[game('g1'),game('g2'),game('final',{status:3})],fetchBoard:async task=>{
  active++;max=Math.max(max,active);seen.push(task.game.id+task.metric);await new Promise(resolve=>setTimeout(resolve,1));active--;return {status:'ready'};
 },onProgress:p=>progress.push(p)});
 assert.equal(result.total,8);assert.equal(result.complete,true);assert.equal(new Set(seen).size,8);assert.equal(max,2);assert.equal(progress.at(-1).completed,8);
});
test('progressive boards, ready empty markets and errors are distinct; failed scan is incomplete',async()=>{
 const calls=new Map(),observed=[];
 const r=await scanMarkets({games:[game()],metrics:['PTS','AST'],sleep:async()=>{},fetchBoard:async({metric})=>{
  const n=(calls.get(metric)||0)+1;calls.set(metric,n);
  if(metric==='AST')throw new Error('Unavailable');
  return {status:n===1?'loading':'ready',rows:[]};
 },onBoard:(task,data)=>observed.push(data.status)});
 assert.equal(r.completed,2);assert.equal(r.failed,1);assert.equal(r.complete,false);assert.ok(observed.includes('error'));assert.ok(observed.includes('loading'));assert.ok(observed.includes('ready'));
});
test('loading markets time out instead of hanging and cancellation prevents late cache writes',async()=>{
 let time=0;const r=await scanMarkets({games:[game()],metrics:['PTS'],now:()=>time,timeoutMs:3,sleep:async()=>{time++;},fetchBoard:async()=>({status:'loading'})});
 assert.equal(r.failed,1);assert.equal(r.complete,false);
 let cancelled=false,writes=0;const c=await scanMarkets({games:[game()],metrics:['PTS'],isCancelled:()=>cancelled,fetchBoard:async()=>{cancelled=true;return {status:'ready'};},onBoard:()=>writes++});
 assert.equal(c.cancelled,true);assert.equal(writes,0);assert.equal(c.complete,false);
});
