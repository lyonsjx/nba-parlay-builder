import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {analyzePortfolio,normalizeWagers,scenario,contractKey,playerEventKey,implies,outcomeBounds,slateDay,weekStart,parseLimit,COMPONENTS} from '../web/portfolio-risk.mjs';
import {portfolioMarkup,scenarioMarkup,readLimits,LIMIT_KEY} from '../web/portfolio-risk-ui.mjs';
const NOW='2026-10-25T04:00:00Z',START='2026-10-25T00:00:00Z';
const leg=(metric='PTS',threshold=20,extra={})=>({id:'leg',gameId:'0022600010',playerId:'101',name:'Player One',gameLabel:'CHI @ MIL',startsAt:START,metric,threshold,...extra});
const ticket=(id,extra={})=>({id,book:'fanduel',currency:'CAD',createdAt:'2026-10-24T20:00:00Z',stake:25,potentialReturn:200,priceSource:'quote',quotedAmerican:700,boostPercent:0,legs:[leg()],settlement:{status:'pending',manual:false},...extra});
const analyze=(records,opts={})=>analyzePortfolio(records,{source:'wager-log',slate:'2026-10-24',now:NOW,...opts});
const confirmed=(status,returned)=>({manual:true,status,returned,settledAt:'2026-10-25T03:00:00Z'});

test('cash, promotional face value, quote payouts and hypothetical payouts stay distinct',()=>{
 const p=analyze([ticket('cash'),ticket('bonus',{stake:5,funding:'bonus',bonusStakeReturned:false,potentialReturn:500}),ticket('estimate',{priceSource:'estimate',quotedAmerican:null,potentialReturn:100})]);
 assert.deepEqual([p.summary.tickets,p.summary.stake,p.summary.cash,p.summary.bonus,p.summary.maxCashLoss],[3,5500,5000,500,5000]);
 assert.equal(p.summary.knownPayout,80000);assert.equal(p.summary.quotePayout,70000);assert.equal(p.summary.hypotheticalPayout,10000);assert.equal(p.summary.confirmedTickets,0);
});
test('logged boosts and stake-return terms are consumed once rather than recalculated',()=>{
 const p=analyze([ticket('boost',{potentialReturn:276.87,boostPercent:30}),ticket('free',{funding:'bonus',stake:5,potentialReturn:505,bonusStakeReturned:true})]);assert.equal(p.summary.knownPayout,78187);assert.equal(p.summary.cash,2500);
});
test('NBA auto wins and losses never become verified money',()=>{
 const p=analyze([ticket('auto-win',{settlement:{status:'won',manual:false,returned:200,profit:175,settledAt:NOW}}),ticket('auto-loss',{settlement:{status:'lost',manual:false,returned:0,settledAt:NOW}})]);assert.equal(p.summary.confirmedTickets,0);assert.equal(p.summary.confirmedReturned,0);assert.equal(p.summary.unconfirmedCash,5000);
});
test('realized return and profit use the same user-confirmed subset, ignoring stored profit',()=>{
 const p=analyze([ticket('win',{settlement:{...confirmed('won',200),profit:999}}),ticket('loss',{settlement:confirmed('lost',0)}),ticket('void',{settlement:confirmed('void',25)}),ticket('bonus',{stake:5,funding:'bonus',settlement:confirmed('won',500)}),ticket('pending')]);
 assert.equal(p.summary.confirmedTickets,4);assert.equal(p.summary.confirmedStaked,7500);assert.equal(p.summary.confirmedReturned,72500);assert.equal(p.summary.confirmedProfit,65000);assert.equal(p.summary.unconfirmedCash,2500);
});
test('inconsistent, missing-time and future financial settlements are unconfirmed',()=>{
 for(const settlement of [confirmed('lost',1),confirmed('void',30),confirmed('won',0),{...confirmed('won',200),settledAt:null},{...confirmed('won',200),settledAt:'2026-10-26T00:00:00Z'}])assert.equal(analyze([ticket('bad',{settlement})]).summary.confirmedTickets,0);
 assert.equal(analyze([ticket('free',{stake:5,funding:'bonus',settlement:confirmed('void',0)})]).summary.confirmedTickets,1);
});
test('research sources, research captures and currency conversions cannot inflate actual stakes',()=>{
 assert.throws(()=>analyze([ticket('r')],{source:'shadow'}),/actual wager-log/);
 const p=analyze([ticket('w'),ticket('r',{researchOnly:true,settlement:confirmed('won',999)}),ticket('pilot',{kind:'pilot'}),ticket('capture',{predictedAt:START}),ticket('usd',{currency:'USD'})]);assert.equal(p.summary.tickets,1);assert.equal(p.summary.cash,2500);assert.equal(p.quality.researchExcluded,3);assert.equal(p.quality.otherCurrencies,1);
});
test('archived duplicates default out; explicitly including genuinely placed archived wagers changes exposure',()=>{
 const records=[ticket('one'),ticket('archive',{archived:true})];assert.equal(analyze(records).summary.tickets,1);const p=analyze(records,{includeArchived:true});assert.equal(p.summary.tickets,2);assert.equal(p.quality.archivedIncluded,1);
});
test('duplicate record copies deduplicate while intentionally distinct logged tickets remain separate',()=>{
 const one=ticket('one');const p=analyze([one,structuredClone(one),ticket('two')]);assert.equal(p.summary.tickets,2);assert.equal(p.quality.duplicateCopies,1);assert.equal(p.exposure.contracts[0].tickets,2);
 const conflict=analyze([one,ticket('one',{stake:30})]);assert.equal(conflict.summary.tickets,0);assert.equal(conflict.quality.conflictingIds,1);
});
test('dates use NBA event date in Toronto, including midnight and daylight transitions',()=>{
 assert.equal(slateDay('2026-10-25T02:00:00Z'),'2026-10-24');assert.equal(slateDay('2026-10-25T04:01:00Z'),'2026-10-25');assert.equal(slateDay('2026-11-01T05:30:00Z'),'2026-11-01');assert.equal(slateDay('2026-11-01T06:30:00Z'),'2026-11-01');assert.equal(slateDay('2026-10-24T20:00:00'),null);assert.equal(weekStart('2026-10-25'),'2026-10-19');assert.equal(weekStart('2026-10-26'),'2026-10-26');assert.equal(weekStart('2026-02-30'),null);
});
test('weekly limits include other slate days and books, excluding bonus credits and next week',()=>{
 const records=[ticket('sat'),ticket('mon',{book:'bet365',legs:[leg('AST',4,{startsAt:'2026-10-19T23:00:00Z'})]}),ticket('next',{legs:[leg('AST',4,{startsAt:'2026-10-26T23:00:00Z'})]}),ticket('free',{funding:'bonus',stake:10})];
 const p=analyze(records,{limits:{daily:25,weekly:49.99}});assert.equal(p.limits.daily.exceeded,false);assert.equal(p.limits.weekly.recordedCash,5000);assert.equal(p.limits.weekly.exceeded,true);assert.match(portfolioMarkup(p),/exceed your/);assert.equal(analyze(records,{limits:{daily:0}}).limits.daily.exceeded,true);
});
test('multi-day tickets count once on earliest game date; missing event dates remain unassigned',()=>{
 const p=analyze([ticket('span',{placedOn:'2026-01-01',legs:[leg(),leg('REB',6,{gameId:'0022600020',startsAt:'2026-10-26T01:00:00Z'})]}),ticket('unknown',{legs:[leg('PTS',20,{startsAt:'missing'})]})],{limits:{weekly:10}});
 assert.equal(p.summary.tickets,1);assert.equal(p.quality.multiDateTickets,1);assert.equal(p.limits.unassignedCash,2500);assert.equal(p.limits.weekly.recordedCash,2500);assert.match(portfolioMarkup(p),/outside dated limit checks/);
 const u=analyze([ticket('unknown',{legs:[leg('PTS',20,{startsAt:'missing'})]})],{slate:'unknown',limits:{daily:0,weekly:0}});assert.equal(u.summary.cash,2500);assert.equal(u.limits.daily.available,false);assert.equal(u.limits.weekly.available,false);assert.equal(u.limits.daily.exceeded,false);
});
test('repeated exact milestones span sportsbooks but never merge separate games',()=>{
 const p=analyze([ticket('a'),ticket('b',{book:'bet365'}),ticket('c',{legs:[leg('PTS',20,{gameId:'0022600011'})]})]);assert.equal(p.exposure.players[0].tickets,3);assert.equal(p.exposure.contracts.find(c=>c.tickets===2).legs[0].gameId,'0022600010');assert.equal(p.exposure.games[0].tickets,2);assert.equal(p.exposure.events.length,2);
});
test('nested targets and component supersets are exact implications, not correlations',()=>{
 const p=analyze([ticket('a',{legs:[leg('PTS',20)]}),ticket('b',{legs:[leg('PTS',15)]}),ticket('c',{legs:[leg('PRA',20)]})]);assert.equal(p.exposure.logical.length,2);assert.equal(p.exposure.statistical.length,1);assert.equal(p.exposure.ticketLinks.length,2);assert.ok(p.exposure.logical.every(r=>r.type==='logical-implication'));
});
test('same-player PTS/PRA exposures can overlap without either implying the other',()=>{
 const p=analyze([ticket('a',{legs:[leg('PTS',20)]}),ticket('b',{legs:[leg('PRA',30)]}),ticket('c',{legs:[leg('AST',4)]})]);const r=p.exposure.statistical.find(r=>[r.a.metric,r.b.metric].includes('PRA')&&[r.a.metric,r.b.metric].includes('PTS'));assert.deepEqual(r.sharedComponents,['PTS']);assert.equal(r.correlation,null);assert.equal(p.dependency.portfolioWinProbability,null);assert.equal(p.dependency.portfolioLossProbability,null);
});
test('confirmed stable IDs are necessary for player and logical matching',()=>{
 const p=analyze([ticket('a',{legs:[leg('PTS',20,{playerId:null})]}),ticket('b',{legs:[leg('PTS',20,{playerId:null})]})]);assert.equal(p.summary.cash,5000);assert.equal(p.exposure.players.length,0);assert.equal(p.exposure.contracts.length,0);assert.equal(p.exposure.logical.length,0);assert.equal(p.exposure.ticketLinks.length,0);assert.equal(p.quality.missingPlayerIds,2);
});
test('missing legs retain known money but limit outcome matching',()=>{
 const p=analyze([ticket('one',{legs:[leg(),leg('ALIEN',20)]}),ticket('two',{legs:[leg()]})]);assert.equal(p.summary.cash,5000);assert.equal(p.quality.invalidLegs,1);assert.equal(p.exposure.ticketLinks.length,0);assert.equal(scenario(p,{eventKey:playerEventKey(leg()),metric:'PTS',total:25}).affected[0].status,'undetermined');
});
test('team exposure uses both matchup teams with aliases and refuses conflicting or unknown labels',()=>{
 const p=analyze([ticket('a',{legs:[leg('PTS',20,{gameLabel:'TOR @ WSH'})]}),ticket('b',{legs:[leg('AST',4,{gameLabel:'TOR @ WAS'})]})]);assert.deepEqual(p.exposure.teams.map(t=>t.key),['TOR','WAS']);assert.ok(p.exposure.teams.every(t=>t.tickets===2));
 const bad=analyze([ticket('a'),ticket('b',{legs:[leg('AST',4,{gameLabel:'CHI @ BOS'})]})]);assert.equal(bad.exposure.teams.length,0);assert.equal(bad.exposure.unknownTeamGames.length,1);
});
test('stat-category concentrations count leg references and overlapping ticket exposure separately',()=>{
 const p=analyze([ticket('a',{legs:[leg(),leg('REB',6)]}),ticket('b',{legs:[leg('PTS',15)]})]);assert.deepEqual(p.exposure.categories.map(c=>[c.key,c.tickets,c.legReferences,c.cashAtStake]),[['PTS',2,2,5000],['REB',1,1,2500]]);
});
test('one final-stat miss rules out multiple tickets but does not create actual loss records',()=>{
 const records=[ticket('a',{legs:[leg(),leg('REB',6,{playerId:'102'})]}),ticket('b',{book:'bet365',legs:[leg('PTS',15)]}),ticket('c',{funding:'bonus',stake:5,legs:[leg('PTS',10)]})],before=JSON.stringify(records),p=analyze(records);
 const r=scenario(p,{eventKey:playerEventKey(leg()),metric:'PTS',total:14});assert.equal(r.ruledOutTickets,2);assert.equal(r.cashOnRuledOutTickets,5000);assert.equal(r.affected.find(t=>t.ticketId==='c').status,'requirements-met');assert.equal(JSON.stringify(records),before);assert.equal(p.summary.confirmedReturned,0);assert.match(scenarioMarkup(r),/not a forecast/);
});
test('meeting one leg leaves other players and stats unresolved',()=>{
 const p=analyze([ticket('a',{legs:[leg(),leg('REB',6)]})]),r=scenario(p,{eventKey:playerEventKey(leg()),metric:'PTS',total:25});assert.equal(r.affected[0].status,'undetermined');assert.equal(r.affected[0].unknown.length,1);
});
test('nonnegative composite and three-point logic is bounded in both directions',()=>{
 assert.deepEqual(outcomeBounds('FG3M',5,'PTS'),{min:15,max:null});assert.deepEqual(outcomeBounds('PTS',10,'FG3M'),{min:0,max:3});assert.deepEqual(outcomeBounds('PRA',12,'PTS'),{min:0,max:12});assert.deepEqual(outcomeBounds('REB',6,'PRA'),{min:6,max:null});assert.deepEqual(outcomeBounds('PTS',20,'REB'),{min:0,max:null});assert.ok(implies(leg('FG3M',5),leg('PTS',15)));assert.equal(implies(leg('PTS',15),leg('FG3M',5)),false);
});
test('implications and scenario bounds are sound against enumerated feasible basketball totals',()=>{
 const keys=['PTS','REB','AST','FG3M','PRA','PR','PA','RA'];
 for(let threes=0;threes<=4;threes++)for(let points=3*threes;points<=15;points++)for(let reb=0;reb<=8;reb++)for(let ast=0;ast<=8;ast++){
  const vals={PTS:points,REB:reb,AST:ast,FG3M:threes,PRA:points+reb+ast,PR:points+reb,PA:points+ast,RA:reb+ast};
  for(const a of keys)for(const b of keys){const bound=outcomeBounds(a,vals[a],b);assert.ok(vals[b]>=bound.min);if(bound.max!==null)assert.ok(vals[b]<=bound.max);if(vals[a]>0&&implies(leg(a,vals[a]),leg(b,Math.max(1,bound.min))))assert.ok(vals[b]>=Math.max(1,bound.min));}
 }
});
test('invalid scenario totals and player/game substitutions are rejected',()=>{
 const p=analyze([ticket('a')]);for(const value of [-1,1.5,NaN,Infinity])assert.throws(()=>scenario(p,{eventKey:playerEventKey(leg()),metric:'PTS',total:value}));assert.throws(()=>scenario(p,{eventKey:'different',metric:'PTS',total:20}));assert.throws(()=>scenario(p,{eventKey:playerEventKey(leg()),metric:'bad',total:20}));
});
test('unknown prices never become zero-priced certainty or reconstructed payouts',()=>{
 const p=analyze([ticket('a',{potentialReturn:null}),ticket('b',{potentialReturn:NaN}),ticket('c',{potentialReturn:1e20})]);assert.equal(p.summary.payoutUnknown,3);assert.equal(p.summary.knownPayout,0);assert.equal(p.summary.cash,7500);assert.match(portfolioMarkup(p),/3 ticket payouts unknown/);
});
test('malformed stake records are explicitly excluded; malformed event dates never normalize into valid days',()=>{
 const p=analyze([null,ticket('fraction',{stake:25.001}),ticket('negative',{stake:-25}),ticket('nan',{stake:NaN}),ticket('valid')]);assert.equal(p.summary.tickets,1);assert.equal(p.quality.invalidTickets,4);assert.match(portfolioMarkup(p),/Coverage is incomplete/);assert.equal(slateDay('2026-02-30T20:00:00Z'),null);for(const metric of ['__proto__','constructor','toString']){const bad=analyze([ticket('bad-stat',{legs:[leg(metric,20)]})]);assert.equal(bad.summary.cash,2500);assert.equal(bad.quality.invalidLegs,1);assert.throws(()=>outcomeBounds(metric,20,'PTS'));}
});
test('limits validate cents, persist an optional zero cap, and reject corrupted preferences',()=>{
 assert.equal(parseLimit(''),null);assert.equal(parseLimit('0'),0);assert.equal(parseLimit('25.01'),25.01);for(const v of ['-1','1.001','1e2','no',Infinity])assert.throws(()=>parseLimit(v));assert.deepEqual(readLimits({getItem:key=>{assert.equal(key,LIMIT_KEY);return '{"version":1,"daily":0,"weekly":100}';}}),{daily:0,weekly:100});assert.throws(()=>readLimits({getItem:()=>'{bad'}),/could not be read/);
});
test('untrusted labels are escaped in portfolio and scenario markup',()=>{
 const l=leg('PTS',20,{name:'<img src=x onerror=alert(1)>'}),p=analyze([ticket('a',{legs:[l]}),ticket('b',{legs:[l]})]);assert.equal(portfolioMarkup(p).includes('<img'),false);assert.ok(portfolioMarkup(p).includes('&lt;img'));assert.equal(scenarioMarkup(scenario(p,{eventKey:playerEventKey(l),metric:'PTS',total:0})).includes('<img'),false);
});
test('empty slate remains an empty analytical view without recovery advice',()=>{
 const p=analyze([]);assert.equal(p.summary.cash,0);assert.equal(p.summary.tickets,0);assert.equal(p.dependency.portfolioWinProbability,null);assert.equal(p.limits.weekly.recordedCash,0);assert.doesNotMatch(portfolioMarkup(p),/increase.*stake|recover.*loss/i);
});
test('portfolio modules cannot call wager or model mutations',()=>{
 const code=readFileSync(new URL('../web/portfolio-risk-ui.mjs',import.meta.url),'utf8');assert.equal((code.match(/fetcher\('/g)||[]).length,1);assert.ok(code.includes("fetcher('/api/bets',{cache:'no-store'})"));assert.doesNotMatch(code,/method\s*:\s*['"](?:POST|PUT|DELETE)|\/api\/shadow|\/api\/parlay|\/settlement/);assert.equal(Object.keys(COMPONENTS).length,11);
});
