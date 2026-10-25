import test from 'node:test';
import assert from 'node:assert/strict';
import {boostStatusLines} from '../web/boost-status.mjs';
test('same-book pending boosts produce one clear automatic status',()=>{
 const lines=boostStatusLines([{book:'fanduel'},{book:'fanduel'}],{fanduel:{message:'Fresh player prop prices are unavailable; retrying automatically.'}});
 assert.equal(lines.length,1);assert.match(lines[0],/FanDuel · 2 boosts:/);assert.match(lines[0],/player prop prices/);assert.doesNotMatch(lines[0],/Needs refresh/);
});
test('independent books keep their own causes',()=>{
 assert.deepEqual(boostStatusLines([{book:'fanduel'},{book:'bet365'}],{fanduel:{message:'Price allowance reached.'},bet365:{message:'Updating history automatically…'}}),['FanDuel · 1 boost: Price allowance reached.','bet365 · 1 boost: Updating history automatically…']);
});
test('startup is automatic and absent offers remain silent',()=>{
 assert.deepEqual(boostStatusLines([]),[]);assert.match(boostStatusLines([{book:'fanduel'}])[0],/automatically/);
});
