import test from 'node:test';
import assert from 'node:assert/strict';
import {ticketGoal} from '../web/ticket-goal.mjs';
import {restoreLegs} from '../web/points-math.mjs';

const leg=american=>({book:'fanduel',american,gameId:'g'});
test('$25 to $200 over six legs needs 8x unboosted and about -241 per leg',()=>{
 const goal=ticketGoal();
 assert.equal(goal.requiredDecimal,8);
 assert.equal(goal.remainingSlots,6);
 assert.ok(Math.abs(goal.payoutPace-Math.SQRT2)<1e-12);
});
test('profit boosts lower the required base odds and apply once to profit',()=>{
 const goal=ticketGoal({boost:70});
 assert.ok(Math.abs(goal.requiredDecimal-(1+7/1.7))<1e-12);
 const seven=Array.from({length:7},()=>leg(-200));
 const example=ticketGoal({legs:seven,legGoal:7,quoted:'+1778',boost:70,returnGoal:780});
 assert.ok(Math.abs(example.estimatedReturn-780.65)<1e-9);
 assert.equal(example.returnMet,true);
 assert.equal(example.quoteUsed,true);
});
test('remaining pace accounts for selected legs without compounding the boost again',()=>{
 const goal=ticketGoal({legs:[leg(-200),leg(-200)],boost:70});
 assert.equal(goal.remainingSlots,4);
 assert.ok(Math.abs(2.25*goal.payoutPace**4-goal.requiredDecimal)<1e-12);
 assert.ok(Math.abs(goal.estimatedReturn-78.125)<1e-9);
});
test('six -500 legs fall short of the payout goal despite their high implied chances',()=>{
 const goal=ticketGoal({legs:Array.from({length:6},()=>leg(-500))});
 assert.equal(goal.remainingSlots,0);
 assert.equal(goal.returnMet,false);
 assert.ok(Math.abs(goal.estimatedReturn-25*1.2**6)<1e-9);
});
test('eight legs restore intact; the ninth is beyond the supported cap',()=>{
 const rows=Array.from({length:9},(_,i)=>({...leg(-200),id:'g:'+i+':PTS:20',playerId:String(i),metric:'PTS',threshold:20}));
 assert.equal(restoreLegs(rows,[{metric:'PTS',step:5}]).length,8);
});
test('invalid goals, counts and boosts do not create misleading targets',()=>{
 for(const settings of [{stake:0},{returnGoal:20},{legGoal:9},{legGoal:6.5},{boost:-1}]){
  assert.throws(()=>ticketGoal(settings));
 }
});
