import test from 'node:test';import assert from 'node:assert/strict';
import {cashWinnings,fundedTicketGoal,MOONSHOT_PRESET} from '../web/ticket-funding.mjs';
import {ticketGoal} from '../web/ticket-goal.mjs';import {optimizeExact} from '../web/exact-optimizer.mjs';
const now=Date.parse('2026-10-23T16:00:00Z');
function leg(i,p=40,d=3,extra={}){return {id:String(i),gameId:'0022600007',playerId:String(i),book:'fanduel',name:'Player '+i,team:'DEN',metric:'PTS',threshold:20,american:d>=2?(d-1)*100:-100/(d-1),startsAt:'2026-10-24T01:00:00Z',checkedAt:new Date(now).toISOString(),gameStatus:1,recommendation:{status:'ready',eligible:true,estimatedHit:p,lower:p-10,edge:p-100/d,current:{hits:4,n:10},prior:{hits:8,n:20},priorGames:20,effectiveGames:30},...extra};}
test('FanDuel free-bet stake is excluded: $5 at +10000 pays $500, compared with $505 cash return',()=>{
 assert.equal(cashWinnings(101,{stake:5,funding:'bonus'}),500);assert.equal(cashWinnings(101,{stake:5}),505);
 assert.equal(cashWinnings(101,{stake:5,funding:'bonus',bonusStakeReturned:true}),505);
 assert.equal(cashWinnings(101,{stake:5,funding:'bonus',boost:30}),650);
});
test('free-bet denominations and editable targets derive the correct required price',()=>{
 for(const [stake,target,decimal] of [[2.5,500,201],[5,500,101],[10,500,51],[25,500,21],[100,1000,11]]){
  const g=fundedTicketGoal({funding:'bonus',stake,returnGoal:target});assert.equal(g.requiredDecimal,decimal);assert.equal(g.cashOutlay,0);
  assert.ok(Math.abs(cashWinnings(g.requiredDecimal,g)-target)<1e-9);
 }
 const boosted=fundedTicketGoal({funding:'bonus',stake:10,returnGoal:500,boost:30});assert.ok(Math.abs(cashWinnings(boosted.requiredDecimal,boosted)-500)<1e-9);
});
test('cash default goals, actual quotes, boosts, and remaining payout pace retain their prior math',()=>{
 const rows=[leg(1),leg(2)];for(const boost of [0,30,70]){const args={stake:25,returnGoal:200,legGoal:6,legs:rows,boost,quoted:'+775'},old=ticketGoal(args),next=fundedTicketGoal(args);for(const key of Object.keys(old))assert.equal(next[key],old[key]);}
 const g=fundedTicketGoal({stake:5,returnGoal:500,funding:'bonus',legs:[leg(1)],quoted:'+10000'});assert.equal(g.estimatedReturn,500);assert.equal(g.returnMet,true);
});
test('funding and promotion term validation fails closed',()=>{
 for(const changes of [{funding:'free-money'},{funding:'bonus',bonusStakeReturned:'false'},{funding:'bonus',stake:0},{funding:'bonus',stake:10001},{funding:'bonus',returnGoal:0},{funding:'bonus',boost:-1}])assert.throws(()=>fundedTicketGoal(changes));
 assert.equal(fundedTicketGoal({funding:'bonus',stake:25,returnGoal:5}).requiredDecimal,1.2);
 assert.equal(fundedTicketGoal({funding:'bonus',stake:25,returnGoal:5,bonusStakeReturned:true}).requiredDecimal,1);
});
test('moonshot permits supported lower-probability offers while preserving exact game scope and evidence',()=>{
 const rows=Array.from({length:6},(_,i)=>leg(i+1));const r=optimizeExact({...MOONSHOT_PRESET,book:'fanduel',gameId:'0022600007',candidates:rows,now,secondary:false});
 assert.ok(r.primary);assert.equal(r.strategy,'moonshot');assert.equal(r.primary.legs.length,6);assert.equal(r.primary.hypotheticalReturn,3640);assert.equal(r.primary.cashOutlay,0);assert.equal(r.search.provenOptimal,true);
 assert.ok(Math.abs(r.primary.hypotheticalExpectedProfit-r.primary.independentProbability*3640)<1e-10);
 assert.equal(optimizeExact({book:'fanduel',gameId:'0022600007',candidates:rows,now}).primary,null);
 const thin={...rows[0],recommendation:{...rows[0].recommendation,current:{hits:1,n:1},prior:{hits:0,n:0},priorGames:0,effectiveGames:1}};
 assert.equal(optimizeExact({...MOONSHOT_PRESET,book:'fanduel',gameId:'0022600007',candidates:[thin,...rows.slice(1)],now}).primary,null);
});
test('free-bet feasibility checks cash winnings, not gross payout including the credit',()=>{
 const r=leg(1,40,101),opts={book:'fanduel',gameId:'0022600007',funding:'bonus',stake:5,returnGoal:500,legCount:1,minHit:20,positiveEdge:false,now,secondary:false};
 assert.equal(optimizeExact({...opts,candidates:[r]}).primary.totalReturn,500);
 assert.equal(optimizeExact({...opts,returnGoal:500.01,candidates:[r]}).primary,null);
 assert.equal(optimizeExact({...opts,returnGoal:505,bonusStakeReturned:true,candidates:[r]}).primary.totalReturn,505);
 assert.throws(()=>optimizeExact({...opts,strategy:'nonsense',candidates:[r]}),/Standard or Moonshot/);
});
test('funded exact search matches exhaustive enumeration over denominations, boosts, and cash/bonus terms',()=>{
 for(let t=0;t<80;t++){
  const rows=Array.from({length:8},(_,i)=>leg(i+1,30+(i*7+t)%55,2+(i+t)%4));const o={book:'fanduel',gameId:'0022600007',strategy:'moonshot',funding:t%3?'bonus':'cash',bonusStakeReturned:t%4===0,stake:[2.5,5,10,25][t%4],returnGoal:100+(t%5)*100,boost:t%2?30:0,legCount:3,minHit:20,positiveEdge:false,now,secondary:false};
  let best=-1;for(let a=0;a<6;a++)for(let b=a+1;b<7;b++)for(let c=b+1;c<8;c++){
   const selected=[rows[a],rows[b],rows[c]],decimal=selected.reduce((v,l)=>v*(1+l.american/100),1),cash=cashWinnings(decimal,o);
   if(cash+1e-8>=o.returnGoal)best=Math.max(best,selected.reduce((v,l)=>v*l.recommendation.estimatedHit/100,1));
  }
  const r=optimizeExact({...o,candidates:rows});assert.equal(!!r.primary,best>=0,'trial '+t);if(r.primary)assert.ok(Math.abs(r.search.objectiveValue-best)<1e-14,'trial '+t);
 }
});
