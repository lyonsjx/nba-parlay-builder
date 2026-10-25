import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {spawnSync} from 'node:child_process';
import {optimizeParlays} from '../web/parlay-optimizer.mjs';
import {researchTickets} from '../research_optimizer.mjs';
import {leg,now,board,game} from './parlay-fixtures.mjs';

function child(input){const result=spawnSync(process.execPath,['research_optimizer.mjs'],{cwd:new URL('..',import.meta.url),input:JSON.stringify({operation:'optimize',input}),encoding:'utf8'});assert.equal(result.status,0,result.stderr);return JSON.parse(result.stdout);}

test('Node subprocess exactly reproduces captured production optimizer output',()=>{
 const fixture=JSON.parse(fs.readFileSync(new URL('../reports/joint-probability-expanded/optimizer-baseline.json',import.meta.url)));
 assert.deepEqual(child(fixture.input),fixture.result);
});
for(const size of [6,7])test(`Browser/Node exact parity for ${size} legs, boosts, locks and shortfall`,()=>{
 const candidates=Array.from({length:10},(_,i)=>leg(String(i),{playerId:String(i),gameId:'0022600007',american:-200,decimal:1.5}));
 for(const changes of [{},{boost:70},{returnGoal:100000},{lockedLegs:candidates.slice(0,2)}]){
  const input={candidates,book:'fanduel',now,legCount:size,poolLimit:80,beamWidth:160,researchSampleLimit:2,researchSeed:'automated-shadow-v1',...changes};
  assert.deepEqual(child(input),optimizeParlays(input));
 }
});
test('Research wrapper separates objective/display/sample from capped diversity and excludes bad candidates',()=>{
 const rows=Array.from({length:10},(_,i)=>leg(String(i),{playerId:String(i),gameId:'g1',american:-200,decimal:1.5}));
 rows.push(leg('bad',{gameId:'g1',recommendation:{estimatedHit:60}}));
 const input={boards:[board('PTS',rows)],games:[game()],season:'2025-26',seasonType:'Regular Season',now,
  settings:{book:'fanduel',stake:25,returnGoal:200,legCount:6,boost:0,minHit:70,minDecimal:1.2,poolLimit:80,beamWidth:160,researchSampleLimit:2,researchSeed:'fixed',ticketsPerSize:4,diversityLimit:2}};
 const a=researchTickets(input);assert.deepEqual(a,researchTickets(input));assert.equal(a.candidateCount,10);
 assert.ok(a.tickets.length<=6);assert.ok(a.tickets.some(t=>t.groups.includes('objective')));
 assert.ok(a.tickets.some(t=>t.groups.includes('sample')));
 assert.ok(a.tickets.every(t=>t.legs.length===6&&t.legs.every(l=>l.playerId!=='bad')));
 assert.ok(a.tickets.filter(t=>t.groups.includes('diversity')).every(t=>t.objectives.length===0));
});
