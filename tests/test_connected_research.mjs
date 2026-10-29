import test from 'node:test';
import assert from 'node:assert/strict';
import {applyResearchSelection,researchSelectionStamp} from '../web/research-selection.mjs';
import {buttonResearchURL} from '../web/player-explorer.mjs';
import {availableAction,initialSelection,profileHTML,comparisonHTML} from '../web/player-research-view.mjs';
const now=Date.parse('2026-10-29T20:00:00Z'),gameId='0022600144';
const offer=(p='101',metric='PTS',threshold=10)=>({id:`${gameId}:${p}:${metric}:${threshold}`,book:'fanduel',gameId,playerId:p,metric,threshold,american:-200,decimal:1.5,team:'MEM',teamId:1610612763,checkedAt:new Date(now).toISOString(),startsAt:new Date(now+3600000).toISOString(),gameStatus:1});
const a=offer(),b=offer('102'),replacement=offer('103','AST',4);
test('exact slip contract wins over unrelated global player, stat, game and book',()=>{
 const q=new URL(buttonResearchURL({profile:'103',profileMetric:'AST',researchTarget:'4',researchContract:replacement.id,researchFrom:'slip',explorerGame:gameId,explorerBook:'fanduel'},'https://court.test/?player=555&game=0022600000&prop=PTS&book=bet365'),'https://court.test').searchParams;
 assert.equal(q.get('player'),'103');assert.equal(q.get('metric'),'AST');assert.equal(q.get('target'),'4');assert.equal(q.get('replace'),replacement.id);assert.equal(q.get('book'),'fanduel');assert.equal(q.get('game'),gameId);
 assert.equal(initialSelection(null,'REB',null).target,null);assert.equal(initialSelection(null,'PTS','NaN').target,null);
});
test('explicit replacement preserves order, remaining selections and input object',()=>{
 const legs=[a,b],before=JSON.stringify(legs),next=applyResearchSelection({legs,book:'fanduel',gameId,game,replaceId:a.id,row:replacement,now});
 assert.deepEqual(next,[replacement,b]);assert.equal(JSON.stringify(legs),before);assert.notEqual(next[0],replacement);
 assert.equal(researchSelectionStamp(legs),researchSelectionStamp([b,a]));
});
test('wrong book/game/identity, stale, invalid, withdrawn, live and unavailable offers cannot replace a leg',()=>{
 for(const patch of [{book:'bet365'},{gameId:'0022600000'},{identityStatus:'conflict'},{playerId:null},{teamId:999},{team:'LAL'},{priceStale:true},{checkedAt:new Date(now-901000).toISOString()},{checkedAt:new Date(now+121000).toISOString()},{american:0,decimal:1},{offerUnavailable:true},{gameStatus:2},{gameStatus:3},{startsAt:new Date(now-1).toISOString()},{pregame:{availability:{conflict:true}}},{pregame:{availability:{current:true,status:'Out',validUntil:new Date(now+1000).toISOString()}}}]){
  const legs=[a,b],before=JSON.stringify(legs);assert.throws(()=>applyResearchSelection({legs,book:'fanduel',gameId,game,replaceId:a.id,row:{...replacement,...patch},now}),JSON.stringify(patch));assert.equal(JSON.stringify(legs),before);
 }
});
test('changed originals, duplicate contracts/stats and oversized slips require an explicit different choice',()=>{
 const run=(legs,row,replaceId)=>applyResearchSelection({legs,row,replaceId,book:'fanduel',gameId,game,now});
 assert.throws(()=>run([a,b],replacement,'gone'),/original leg has changed/);
 assert.throws(()=>run([a,b],b,a.id),/already in your slip/);
 assert.throws(()=>run([a,{...b,playerId:102}],{...b,id:b.id+'x',threshold:15},a.id),/already has a target/);
 const eight=Array.from({length:8},(_,i)=>offer(String(i+200)));assert.throws(()=>run(eight,replacement),/eight legs/);assert.equal(run(eight,replacement,eight[0].id).length,8);
});
const game={id:gameId,away:{id:1610612763,abbreviation:'MEM'},home:{id:1610612757,abbreviation:'POR'},status:1,startsAt:new Date(now+3600000).toISOString()};
const profile={id:'101',name:'Synthetic One',identityStatus:'verified',team:'MEM',opponent:'POR',current:[],previous:[],markets:[],historySources:[]};
test('research eligibility expires with the observation, not page refresh',()=>{
 const row={...a,priceAt:new Date(now).toISOString(),priceState:'current'};
 assert.equal(availableAction(row,profile,game,now),'');assert.match(availableAction(row,profile,game,now+901000),/fresh pregame/);
 assert.match(availableAction(row,{...profile,identityStatus:'conflict'},game,now),/identity/);
 assert.match(availableAction(row,{...profile,pregame:{availability:{confirmedUnavailable:true,blockedUntil:new Date(now+1000).toISOString()}}},game,now),/ruled out/);
});
test('comparison keeps distinct statistics, missing evidence and accessible game logs',()=>{
 const data={season:'2026-27',priorSeason:'2025-26',book:'fanduel',game};
 const p2={...profile,id:'102',name:'Synthetic Two',current:[{id:'g1',date:'2026-10-28',team:'POR',opponent:'MEM',MIN:24,PTS:12,AST:3}],markets:[]};
 const html=comparisonHTML([profile,p2],[{metric:'REB',target:8},{metric:'AST',target:4}],data);
 assert.match(html,/8\+ REB/);assert.match(html,/4\+ AST/);assert.match(html,/No appearances/);assert.match(html,/0\/1/);
 const card=profileHTML(p2,{metric:'AST',target:4},data,{compact:true,index:1});assert.match(card,/Recent games, minutes/);assert.match(card,/Game log/);assert.match(card,/24/);assert.match(card,/Not confirmed/);assert.doesNotMatch(card,/<select/);
});
