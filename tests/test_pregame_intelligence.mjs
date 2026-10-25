import test from 'node:test';
import assert from 'node:assert/strict';
import {availabilityBlocked,pregameMarkup} from '../web/pregame-intelligence.mjs';
import {candidateDiagnostics} from '../web/exact-candidates.mjs';
import {candidateKind} from '../web/leg-rankings.mjs';
import {prepare} from '../web/automatic-optimizer.mjs';
const now=Date.parse('2026-10-24T21:00:00Z');
const row={id:'r',playerId:'100',name:'Player',team:'BOS',book:'fanduel',gameId:'0022600001',metric:'PTS',threshold:20,american:-200,decimal:1.5,gameStatus:1,startsAt:'2026-10-24T23:00:00Z',checkedAt:new Date(now).toISOString(),recommendation:{status:'ready',eligible:true,estimatedHit:85,lower:70,edge:18,current:{n:10,hits:9},prior:{n:20,hits:18},priorGames:20,effectiveGames:30}};
const out={...row,pregame:{availability:{status:'Out',confirmedUnavailable:true,blockedUntil:'2026-10-24T21:20:00Z',current:true},role:{warnings:['Minutes changed']},probabilitiesAdjusted:false}};
test('Out is excluded by both exact and automatic interactive optimizers; market object survives',()=>{
 const original=structuredClone(out);assert.equal(candidateKind(out,now),null);assert.equal(candidateDiagnostics([out],{book:'fanduel',now}).candidates.length,0);
 assert.equal(prepare([out],{book:'fanduel',gameId:row.gameId,now}).eligible.length,0);assert.deepEqual(out,original);assert.equal(out.recommendation.estimatedHit,85);
});
test('unknown, questionable, probable and stale status do not silently change eligibility',()=>{
 for(const status of ['Unknown','Questionable','Probable','Available']){const r={...out,pregame:{availability:{status,confirmedUnavailable:false}}};assert.equal(candidateKind(r,now),'ranked');}
 assert.equal(availabilityBlocked(out,now+21*60000),false);assert.equal(candidateKind(row,now),'ranked');
});
test('warnings escape provider text, expose timestamps and preserve descriptive labeling',()=>{
 const html=pregameMarkup({...out,pregame:{...out.pregame,assessedAt:new Date(now).toISOString(),role:{warnings:['<script>not safe</script>'],sample:10,last10Mean:30,last10SD:5,p10:20,p90:36}}},now);
 assert.match(html,/Confirmed Out/);assert.match(html,/Role uncertainty/);assert.match(html,/&lt;script&gt;/);assert.doesNotMatch(html,/<script>/);assert.match(html,/probabilities are unchanged/);assert.match(html,/not a minutes prediction/);
});
