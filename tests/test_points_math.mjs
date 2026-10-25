import test from 'node:test';
import assert from 'node:assert/strict';
import {parlayPrice,applyProfitBoost,replacePlayerLeg,priceAvailable,priceSelectable,pricePhase,priceStatus,priceRefreshDue,reconcileLegPrices,restoreLegs,americanOdds,legDecimal} from '../web/points-math.mjs';
const categories=[{metric:'PTS',step:5},{metric:'REB',targets:[2,4,6,8,10,12,14,16]},{metric:'AST',targets:[2,4,6,8,10,12,14]},{metric:'FG3M',targets:[1,2,3,4,5,6,7,8]}];
test('same-game legs calculate an independent-legs estimate automatically',()=>{
 const legs=[{gameId:'a',american:-110},{gameId:'a',american:-110}];
 const result=parlayPrice(legs);
 assert.equal(result.source,'estimate');
 assert.ok(Math.abs(result.decimal-(21/11)**2)<1e-12);
 assert.equal(Math.round(americanOdds(result.decimal)),264);
 assert.equal((20*result.decimal).toFixed(2),'72.89');
});
test('an entered full-ticket quote overrides the estimate and can be cleared',()=>{
 const legs=[{gameId:'a',american:-200},{gameId:'a',american:100}];
 assert.deepEqual(parlayPrice(legs,'+350'),{decimal:4.5,source:'quote'});
 assert.deepEqual(parlayPrice(legs,'-200'),{decimal:1.5,source:'quote'});
 assert.deepEqual(parlayPrice(legs,' '),{decimal:3,source:'estimate'});
});
test('SGP+ mixtures calculate all legs and remain labeled as estimates',()=>{
 const result=parlayPrice([{gameId:'a',american:-200},{gameId:'a',american:100},{gameId:'b',american:150}]);
 assert.deepEqual(result,{decimal:7.5,source:'estimate'});
 assert.equal(americanOdds(result.decimal),650);
});
test('an empty slip has no price and a single leg retains its price',()=>{
 assert.deepEqual(parlayPrice([]),{decimal:null,source:'empty'});
 assert.equal(parlayPrice([{gameId:'a',american:-200}]).decimal,1.5);
});
test('separate games multiply decimal prices',()=>{
 assert.equal(parlayPrice([{gameId:'a',american:-200},{gameId:'b',american:100}]).decimal,3);
});
test('a profit boost increases winnings without boosting the returned stake',()=>{
 const base=parlayPrice([{gameId:'a',american:400}]).decimal;
 const boosted=applyProfitBoost(base,'25');
 assert.equal(americanOdds(boosted),500);
 assert.equal(20*boosted,120);
 assert.equal(20*(boosted-base),20);
});
test('boosts support negative odds and fractional percentages without early rounding',()=>{
 assert.equal(20*applyProfitBoost(1.5,50),35);
 const base=parlayPrice([{gameId:'a',american:-110},{gameId:'a',american:-110}]).decimal;
 assert.equal(applyProfitBoost(base,12.5),1+(base-1)*1.125);
});
test('a boost applies once to the full ticket, using an entered quote when present',()=>{
 const legs=[{gameId:'a',american:100},{gameId:'a',american:100}];
 assert.equal(applyProfitBoost(parlayPrice(legs).decimal,50),5.5);
 assert.ok(Math.abs(applyProfitBoost(parlayPrice(legs,'+450').decimal,30)-6.85)<1e-12);
 assert.equal((20*applyProfitBoost(parlayPrice(legs,'+450').decimal,30)).toFixed(2),'137.00');
});
test('zero and cleared boosts retain base odds; invalid boosts cannot produce a payout',()=>{
 assert.equal(applyProfitBoost(5,0),5);
 assert.equal(applyProfitBoost(5,''),5);
 for(const boost of [-1,'bad',Infinity,NaN,10001])assert.throws(()=>applyProfitBoost(5,boost),/profit boost/);
 for(const price of [null,1,0,Infinity,NaN])assert.throws(()=>applyProfitBoost(price,25),/valid ticket price/);
});
test('nested milestones replace a player leg instead of multiplying it',()=>{
 const first={id:'a:20',gameId:'a',playerId:'1',threshold:20};
 const second={id:'a:25',gameId:'a',playerId:'1',threshold:25};
 const legs=replacePlayerLeg([first],second);
 assert.equal(legs.length,1);assert.equal(legs[0].threshold,25);
});
test('fresh post-tip-off prices remain current; stale quotes are references',()=>{
 const now=Date.parse('2026-10-21T22:00:00Z');
 const row={american:-110,updatedAt:'2026-10-21T21:59:00Z',startsAt:'2026-10-22T02:00:00Z'};
 assert.equal(priceAvailable(row,now),true);
 assert.equal(priceAvailable({...row,updatedAt:'2026-10-21T21:00:00Z'},now),false);
 assert.equal(priceAvailable({...row,startsAt:'2026-10-21T21:00:00Z'},now),true);
 assert.equal(priceSelectable({...row,updatedAt:'2026-10-21T21:00:00Z'}),true);
});
test('different stats for one player coexist but targets within a stat replace',()=>{
 const points={id:'a:1:PTS:20',gameId:'a',playerId:'1',metric:'PTS',threshold:20,american:-200};
 const assists={...points,id:'a:1:AST:4',metric:'AST',threshold:4};
 const higherAssists={...assists,id:'a:1:AST:8',threshold:8};
 const legs=replacePlayerLeg(replacePlayerLeg([points],assists),higherAssists);
 assert.deepEqual(legs,[points,higherAssists]);
 assert.equal(parlayPrice(legs).source,'estimate');
});
test('old saved point targets migrate and intermediate point totals are removed',()=>{
 const old={id:'a:1:20',gameId:'a',playerId:'1',book:'fanduel',threshold:20,american:-200};
 const restored=restoreLegs([old,{...old,id:'a:1:22',threshold:22},{...old,id:'a:1:AST:6',metric:'AST',threshold:6}],categories);
 assert.deepEqual(restored.map(r=>[r.id,r.metric,r.threshold]),[['a:1:PTS:20','PTS',20],['a:1:AST:6','AST',6]]);
 assert.deepEqual(restoreLegs([{...old,metric:'MIN'}],categories),[]);
});
test('saved legs outside the allowed rebound, assist and three targets are removed',()=>{
 const stored=[['REB',1],['REB',16],['REB',18],['AST',5],['AST',14],['AST',16],['FG3M',8],['FG3M',9]].map(([metric,threshold])=>({id:`a:1:${metric}:${threshold}`,gameId:'a',playerId:'1',book:'fanduel',metric,threshold,american:-110}));
 assert.deepEqual(restoreLegs(stored,categories).map(r=>[r.metric,r.threshold]),[['REB',16],['AST',14],['FG3M',8]]);
});
const priceNow=Date.parse('2026-10-21T22:00:00Z');
const savedLeg={id:'a:1:AST:4',gameId:'a',playerId:'1',metric:'AST',book:'fanduel',threshold:4,american:-200,updatedAt:'2026-10-21T21:00:00Z',checkedAt:'2026-10-21T21:30:00Z',startsAt:'2026-10-22T02:00:00Z'};
const bet365={...savedLeg,id:'bet365:a:1:AST:3',book:'bet365',threshold:3,american:163,decimal:2.625};
test('bet365 returns retain feed decimal precision instead of rounded American display odds',()=>{
 assert.equal(legDecimal(bet365),2.625);
 assert.equal(parlayPrice([bet365]).decimal,2.625);
 assert.equal(parlayPrice([bet365,{...bet365,playerId:'2'}]).decimal,2.625**2);
 assert.throws(()=>legDecimal({...bet365,decimal:5}));
});
test('each book restores only its own allowed targets and IDs',()=>{
 const b365Categories=[{metric:'AST',targets:[3,5,7,10,13,15,17,20]}];
 assert.deepEqual(restoreLegs([savedLeg,bet365],b365Categories,'bet365').map(l=>l.id),['bet365:a:1:AST:3']);
 assert.deepEqual(restoreLegs([savedLeg,bet365],categories).map(l=>l.id),[savedLeg.id]);
 assert.throws(()=>parlayPrice([savedLeg,bet365]),/one sportsbook/);
 assert.throws(()=>parlayPrice([savedLeg,bet365],'+450'),/one sportsbook/);
});
test('refreshing one book cannot change prices or availability at the other book',()=>{
 const fresh={...bet365,decimal:2.626,checkedAt:'2026-10-21T22:00:00Z'};
 const result=reconcileLegPrices([savedLeg,bet365],[fresh],{book:'bet365',gameId:'a',metric:'AST',complete:true,checkedAt:fresh.checkedAt});
 assert.equal(result.legs[0],savedLeg);assert.equal(result.legs[1].decimal,2.626);assert.equal(result.oddsChanged,true);
 assert.equal(reconcileLegPrices([bet365],[],{book:'fanduel',gameId:'a',metric:'AST',complete:true,checkedAt:fresh.checkedAt}).changed,false);
});
test('a bet365 market confirmed after tip-off can be live even if its price has not changed',()=>{
 const live={...bet365,startsAt:'2026-10-21T21:00:00Z',checkedAt:'2026-10-21T21:59:40Z'};
 assert.equal(pricePhase(live,priceNow),'live');assert.equal(priceStatus(live,priceNow),'current');
 assert.equal(priceStatus({...live,offerUnavailable:true},priceNow),'unavailable');
});
test('fresh feed checks validate unchanged odds without pretending stale fallbacks were checked',()=>{
 assert.equal(priceStatus(savedLeg,priceNow),'stale');
 const current={...savedLeg,checkedAt:'2026-10-21T21:59:00Z'};
 assert.equal(priceAvailable(current,priceNow),true);
 assert.equal(priceStatus({...current,priceStale:true},priceNow),'stale');
 assert.equal(priceStatus({...current,gameStatus:2},priceNow),'saved');
 assert.equal(priceStatus({...current,offerUnavailable:true},priceNow),'unavailable');
});
test('refreshing a market updates a saved leg in place and does not add new selections',()=>{
 const other={...savedLeg,id:'b:1:AST:4',gameId:'b'};
 const fresh={...savedLeg,american:150,checkedAt:'2026-10-21T21:59:00Z'};
 const result=reconcileLegPrices([savedLeg,other],[fresh],{gameId:'a',metric:'AST',checkedAt:fresh.checkedAt,complete:true});
 assert.equal(result.legs.length,2);assert.equal(result.legs[0].id,savedLeg.id);
 assert.equal(result.legs[0].american,150);assert.equal(result.legs[0].decimal,2.5);
 assert.equal(result.legs[1],other);assert.equal(result.oddsChanged,true);
 assert.equal(priceAvailable(result.legs[0],priceNow),true);
 assert.deepEqual(reconcileLegPrices([],[fresh],{gameId:'a',metric:'AST',complete:true}).legs,[]);
});
test('late snapshots cannot roll back a newer saved price',()=>{
 const current={...savedLeg,american:150,checkedAt:'2026-10-21T21:59:00Z'};
 const result=reconcileLegPrices([current],[savedLeg],{gameId:'a',metric:'AST',checkedAt:savedLeg.checkedAt,complete:true});
 assert.equal(result.changed,false);assert.equal(result.legs[0].american,150);
});
test('a missing selection is marked unavailable only after a complete matching market snapshot',()=>{
 const context={gameId:'a',metric:'AST',checkedAt:'2026-10-21T21:59:00Z',complete:false};
 assert.equal(reconcileLegPrices([savedLeg],[],context).changed,false);
 assert.equal(reconcileLegPrices([savedLeg],[],{...context,metric:'PTS',complete:true}).changed,false);
 const missing=reconcileLegPrices([savedLeg],[],{...context,complete:true});
 assert.equal(missing.legs[0].offerUnavailable,true);assert.equal(missing.legs[0].american,-200);
 assert.equal(parlayPrice(missing.legs).decimal,1.5);
 const fresh={...savedLeg,checkedAt:'2026-10-21T22:00:00Z'};
 assert.equal(reconcileLegPrices(missing.legs,[fresh],{...context,complete:true}).legs[0].offerUnavailable,false);
});
test('automatic price checks refresh in-game markets and skip final games',()=>{
 const current={...savedLeg,checkedAt:'2026-10-21T21:59:00Z'};
 assert.equal(priceRefreshDue(current,0,priceNow),false);
 assert.equal(priceRefreshDue({...current,checkedAt:'2026-10-21T21:50:00Z'},0,priceNow),true);
 assert.equal(priceRefreshDue(savedLeg,priceNow-60000,priceNow),false);
 assert.equal(priceRefreshDue({...savedLeg,gameStatus:2},0,priceNow),true);
 assert.equal(priceRefreshDue({...savedLeg,gameStatus:3},0,priceNow),false);
 assert.equal(priceRefreshDue({...current,checkedAt:undefined},0,priceNow),true);
});
test('tip-off does not lock selections or pass a pregame snapshot off as live',()=>{
 const now=Date.parse('2026-10-22T02:01:00Z');
 const pregame={...savedLeg,updatedAt:'2026-10-22T01:59:00Z',checkedAt:'2026-10-22T01:59:00Z',gameStatus:2};
 assert.equal(priceStatus(pregame,now),'saved');
 assert.equal(pricePhase(pregame,now),'saved');
 assert.equal(priceSelectable(pregame),true);
 const live={...pregame,updatedAt:'2026-10-22T02:00:30Z',checkedAt:'2026-10-22T02:00:45Z'};
 assert.equal(priceStatus(live,now),'current');
 assert.equal(pricePhase(live,now),'live');
 assert.equal(priceAvailable({...live,gameStatus:1},now),true);
 assert.equal(priceStatus(live,now+180000),'stale');
 assert.equal(priceStatus({...live,priceStale:true},now),'stale');
 assert.equal(priceSelectable({...live,offerUnavailable:true}),true);
 assert.equal(priceStatus({...live,gameStatus:3},now),'final');
 assert.equal(priceSelectable({...live,gameStatus:3}),true);
 assert.equal(priceSelectable({...live,american:0}),false);
});

test('FanLine Wire confirms unchanged live FanDuel prices using the snapshot check time',()=>{
 const leg={...savedLeg,sourceProvider:'fanlinewire',gameStatus:2,startsAt:'2026-10-21T21:00:00Z',updatedAt:'2026-10-21T20:00:00Z',checkedAt:'2026-10-21T21:59:40Z'};
 assert.equal(pricePhase(leg,Date.parse('2026-10-21T22:00:00Z')),'live');
 const r=reconcileLegPrices([{...savedLeg,book:'fanduel'}],[{...leg,american:150}],{book:'fanduel',gameId:leg.gameId,metric:leg.metric,complete:true,checkedAt:leg.checkedAt});assert.equal(r.legs[0].sourceProvider,'fanlinewire');
});
