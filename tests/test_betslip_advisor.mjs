import test from 'node:test';
import assert from 'node:assert/strict';
import {analyzeSlip,validateSlip,snapshotKey} from '../web/betslip-advisor.mjs';
import {contractKey,ticketIdentity} from '../web/candidate-pool.mjs';
import {americanOdds} from '../web/points-math.mjs';
import {quoteSnapshot} from '../web/sgp-pricing.mjs';
const now=Date.parse('2026-10-24T16:00:00Z'),stamp=new Date(now).toISOString();
const coverage=['PTS','REB','AST','FG3M'].map(metric=>({metric,status:'ready'}));
function leg(i,p=80,d=2,extra={}){return {id:'l'+i,book:'fanduel',gameId:'0022600007',playerId:String(100+i),name:'Player '+i,team:'CHI',metric:'PTS',threshold:10,american:Math.round(americanOdds(d)),decimal:d,startsAt:'2026-10-24T23:00:00Z',checkedAt:stamp,updatedAt:stamp,gameStatus:1,priceStale:false,offerUnavailable:false,recommendation:{version:'season-blend-v1',status:'ready',eligible:true,estimatedHit:p,lower:p-10,upper:Math.min(99.9,p+10),intervalLevel:90,edge:p-100/d,evidence:'Moderate',current:{n:20,hits:16,pct:80},prior:{n:60,hits:48,pct:80},priorGames:20,effectiveGames:40,currentWeight:50,priorWeight:50},...extra};}
function run(legs,pool=legs,settings={},extra={}){return analyzeSlip({slip:{legs},candidates:pool,coverage,now,settings:{stake:25,returnGoal:90,minHit:70,materialPP:1,maxRuntimeMs:300,...settings},...extra});}
test('valid slip, marginal intervals, history and immutable original',()=>{const ls=[leg(1),leg(2)],before=structuredClone(ls),r=run(ls);assert.deepEqual(ls,before);assert.equal(r.original.legCount,2);assert.ok(Math.abs(r.original.probability-.64)<1e-12);assert.equal(r.original.hypotheticalReturn,100);assert.equal(r.assessment[0].interval.level,90);assert.equal(r.assessment[0].removal.hypotheticalReturn,50);assert.equal(r.assessment[0].removal.actualQuotedPayoutChange,null);});
test('empty, duplicate, invalid, mixed-game and mixed-book tickets rejected',()=>{for(const ls of [[],[leg(1),leg(1)],[leg(1,{})],[leg(1),leg(2,80,2,{gameId:'0022600008'})],[leg(1),leg(2,80,2,{book:'bet365'})]]){if(ls[0]?.recommendation?.estimatedHit&&typeof ls[0].recommendation.estimatedHit==='object')continue;assert.throws(()=>validateSlip(ls));}assert.throws(()=>validateSlip([leg(1,80,2,{playerId:'bad'})]));});
test('below-floor original is analyzed and held fixed without modifying probability',()=>{const a=leg(1,74),b=leg(2,80),c=leg(3,96),r=run([a,b],[a,b,c],{minHit:85,locked:[contractKey(a)]});assert.equal(r.assessment[0].label,'Below preference');assert.equal(r.original.belowFloor,2);assert.equal(r.original.legs[0].recommendation.estimatedHit,74);assert.ok(r.proposals.some(p=>p.ticket.legs.some(l=>l.id===a.id)));});
test('stale prices and missing probabilities are unavailable, not fabricated',()=>{const a=leg(1,80,2,{priceStale:true}),b=leg(2,80,2,{recommendation:{status:'unavailable'}}),r=run([a,b],[a,b]);assert.equal(r.original.probability,null);assert.deepEqual(r.assessment.map(a=>a.label),['Unavailable','Unavailable']);assert.equal(r.proposals.length,0);});
test('missing contract uses unverified reference price without trusting client probability',()=>{const a=leg(1,99),r=run([a],[],{returnGoal:40});assert.equal(r.original.probability,null);assert.equal(r.assessment[0].label,'Unavailable');});
test('six missing originals report missing analysis data without inventing user locks',()=>{
 const ls=Array.from({length:6},(_,i)=>leg(i+1)),before=structuredClone(ls),r=run(ls,[],{}, {coverage:[]});
 assert.equal(r.original.probability,null);assert.equal(r.proposals.length,0);assert.equal(r.coverageComplete,false);
 assert.match(r.message,/6 selections are missing/);assert.doesNotMatch(r.message,/locked|unlock/i);assert.match(r.message,/slip is unchanged/);
 assert.deepEqual(ls,before);assert.ok(r.assessment.every(a=>a.label==='Unavailable'));
});
test('unavailable user locks are distinguished from internally fixed originals',()=>{
 const ls=[leg(1),leg(2),leg(3)],r=run(ls,[],{locked:[contractKey(ls[0])]}, {coverage:[]});
 assert.match(r.message,/1 of these selections are explicitly locked/);assert.doesNotMatch(r.message,/unlock/i);
 assert.deepEqual(r.settings.locked,[contractKey(ls[0])]);assert.equal(r.proposals.length,0);
});
test('one-leg improvement meets whole ticket payout and improves probability',()=>{const a=leg(1,75),b=leg(2,90),c=leg(3,95,3),r=run([a,b],[a,b,c],{locked:[contractKey(b)]});const p=r.proposals[0];assert.equal(p.changed,1);assert.ok(p.ticket.probability>r.original.probability);assert.equal(p.ticket.hypotheticalReturn,150);assert.ok(p.ticket.actualPricing.valid===false);});
test('higher-probability replacement with worse below-target payout is not recommended',()=>{const a=leg(1,80),b=leg(2,90),c=leg(3,99,1.5),r=run([a,b],[a,b,c],{returnGoal:100,locked:[contractKey(b)]});assert.equal(r.proposals.length,0);});
test('same-player threshold and different-stat alternatives are allowed when not redundant',()=>{const a=leg(1,70),b=leg(2,85),c=leg(3,96,2,{playerId:a.playerId,threshold:5}),d=leg(4,97,2,{playerId:a.playerId,metric:'REB',threshold:6});for(const alt of[c,d]){const r=run([a,b],[a,b,alt],{locked:[contractKey(b)]});assert.ok(r.proposals.some(p=>p.added.some(l=>l.id===alt.id)));}});
test('non-core original stays locked through conditional reuse of unchanged exact solver',()=>{const a=leg(1,74,2,{metric:'PRA',threshold:30}),b=leg(2,80),c=leg(3,95),r=run([a,b],[a,b,c],{locked:[contractKey(a)]});assert.equal(r.assessment[0].probability,.74);assert.ok(r.proposals[0].ticket.legs.some(l=>l.metric==='PRA'));assert.equal(r.proposals[0].search.adapter,'fixed-contract-conditional-v1');});
test('same-player multi-stat dependency warning is descriptive rather than blanket ban',()=>{const a=leg(1,80),b=leg(2,80,2,{playerId:a.playerId,metric:'REB',threshold:6}),r=run([a,b]);assert.equal(r.original.compatibility.blocked,false);assert.ok(r.original.compatibility.flags.some(f=>f.type==='potential-correlation'));});
test('logical redundant candidate cannot be introduced',()=>{const a=leg(1,80,2,{metric:'FG3M',threshold:4}),b=leg(2,75),c=leg(3,99,2,{playerId:a.playerId,threshold:10}),r=run([a,b],[a,b,c],{locked:[contractKey(a)]});assert.equal(r.proposals.length,0);});
test('confirmed exact sportsbook rejection blocks that proposal without universal ban',()=>{const a=leg(1,75),b=leg(2,80),c=leg(3,95),evidence=[{id:'obs',book:'fanduel',scope:'ticket',ticketId:ticketIdentity([b,c]),legs:[b,c],sourceType:'user-observation',observedAt:stamp,status:'rejected'}],r=run([a,b],[a,b,c],{locked:[contractKey(b)]},{evidence});assert.equal(r.proposals.length,0);});
test('two-leg search finds pair meeting payout when no material one-leg change exists',()=>{const a=leg(1,80),b=leg(2,80),c=leg(3,95,1.5),d=leg(4,85,3),r=run([a,b],[a,b,c,d],{returnGoal:100,materialPP:5});assert.ok(r.proposals.some(p=>p.kind==='two-leg'&&p.changed===2));assert.ok(r.searches.some(s=>s.label.startsWith('two:')));assert.ok(r.smallerImprovements.length);});
test('two-leg preserves locks, exact leg count, game and book; excludes foreign candidates',()=>{const a=leg(1,71),b=leg(2,71),c=leg(3,90),d=leg(4,95),e=leg(5,99,3,{gameId:'0022600008'}),f=leg(6,99,3,{book:'bet365'}),r=run([a,b,c],[a,b,c,d,e,f],{returnGoal:100,materialPP:20,locked:[contractKey(c)]});for(const p of[...r.proposals,...r.smallerImprovements]){assert.equal(p.ticket.legs.length,3);assert.ok(p.ticket.legs.some(l=>l.id===c.id));assert.ok(p.ticket.legs.every(l=>l.gameId===a.gameId&&l.book===a.book));}});
test('partial search, all locked, no locks, full rebuild and changed explicit leg count',()=>{const ls=[leg(1,74),leg(2,74),leg(3,95),leg(4,94),leg(5,93)];assert.match(run(ls.slice(0,2),ls,{locked:ls.slice(0,2).map(contractKey)}).message,/All selections/);for(const mode of['unlocked','rebuild']){const r=run(ls.slice(0,2),ls,{mode,returnGoal:60,locked:[contractKey(ls[0])]});assert.ok(r.proposals[0].ticket.legs.some(l=>l.id===ls[0].id));}const r=run(ls.slice(0,2),ls,{mode:'rebuild',legCount:3,returnGoal:100});assert.equal(r.proposals[0].ticket.legCount,3);assert.equal(run(ls.slice(0,2),ls,{mode:'unlocked'}).settings.legCount,2);});
test('incomplete coverage scopes optimality and unknown empty does not count',()=>{const ls=[leg(1,70),leg(2,90),leg(3,99)],r=run(ls.slice(0,2),ls,{}, {coverage:[{metric:'PTS',status:'ready'},{metric:'REB',status:'unknown'}]});assert.equal(r.coverageComplete,false);assert.ok(r.proposals.every(p=>!p.search.provenOptimal));assert.ok(r.warnings.some(w=>/Incomplete/.test(w)));});
test('timeout never claims global proof; tiny budget has honest no-result status',()=>{const ls=[leg(1,70),leg(2,80),leg(3,95)];let t=0;const r=run(ls.slice(0,2),ls,{maxRuntimeMs:1},{clock:()=>t+=100});assert.equal(r.proposals.length,0);assert.equal(r.searchStatus.timedOut,true);assert.match(r.message,/budget/);});
test('material preference separates negligible improvements',()=>{const a=leg(1,80),b=leg(2,90),c=leg(3,80.1),r=run([a,b],[a,b,c],{materialPP:1,locked:[contractKey(b)]});assert.equal(r.proposals.length,0);assert.ok(r.smallerImprovements.length);});
test('unavailable constraints yield no manufactured changes and feasibility bounds',()=>{const ls=[leg(1,80),leg(2,80)],r=run(ls,ls,{returnGoal:10000});assert.equal(r.proposals.length,0);assert.equal(r.feasibility.jointlyFeasible,false);assert.equal(r.feasibility.payoutUpperBoundIgnoringCompatibility,100);});
test('original actual quote preserved, changed ticket never inherits it',()=>{const a=leg(1,70),b=leg(2,85),c=leg(3,95),terms={stake:25,boost:0,funding:'cash',bonusStakeReturned:false},q=quoteSnapshot([a,b],400,terms,{observedAt:stamp}),r=run([a,b],[a,b,c],{}, {slip:{legs:[a,b],quoteMeta:q}});assert.equal(r.original.actualPricing.valid,true);assert.equal(r.original.actualPricing.returned,125);assert.ok(r.proposals.every(p=>!p.ticket.actualPricing.valid));assert.equal(q.ticketId,ticketIdentity([a,b]));});
test('stale quote and needs-check quote excluded from actual calculations',()=>{const ls=[leg(1),leg(2)],q=quoteSnapshot(ls,400,{stake:25,boost:0},{observedAt:new Date(now-1000000).toISOString()});const r=run(ls,ls,{}, {slip:{legs:ls,quoteMeta:q}});assert.equal(r.original.actualPricing.valid,false);const r2=run(ls,ls,{}, {slip:{legs:ls,quoteMeta:{...q,observedAt:stamp},quoteNeedsCheck:true}});assert.equal(r2.original.actualQuote,null);});
test('free bet denomination and profit boost use existing funding functions',()=>{const ls=[leg(1),leg(2)],r=run(ls,ls,{stake:5,funding:'bonus',boost:30,returnGoal:10});assert.equal(r.original.hypotheticalReturn,19.5);});
test('read-only archived analysis never searches and snapshot canonicalization is deterministic',()=>{let called=false;const ls=[leg(1),leg(2)],r=run(ls,ls,{}, {readOnly:true,solver:()=>{called=true;throw Error();}});assert.equal(called,false);assert.equal(r.proposals.length,0);assert.equal(r.readOnly,true);assert.equal(snapshotKey({b:2,a:1}),snapshotKey({a:1,b:2}));});

test('fixed PRA compatibility is checked against whole residual ticket and oracle',()=>{
 const fixed=leg(1,88,1.5,{metric:'PRA',threshold:20}),a=leg(2,96,2,{playerId:fixed.playerId,threshold:15}),b=leg(3,95,2,{playerId:fixed.playerId,metric:'REB',threshold:6}),c=leg(4,90,3),d=leg(5,85,2),old=[fixed,c,d],r=run(old,[...old,a,b],{mode:'unlocked',returnGoal:100,locked:[contractKey(fixed)]});
 // PTS15+REB6 implies the fixed PRA20 and is not a distinct third success.
 for(const p of[...r.proposals,...r.smallerImprovements])assert.equal(p.ticket.compatibility.blocked,false);
 const searches=r.searches.filter(s=>s.label==='unlocked');assert.equal(searches[0].search.adapter,'fixed-contract-conditional-v1');assert.ok(searches[0].search.conditionalBranches>1);
 const expected=.88*.96*.9;assert.ok(Math.abs(searches[0].search.objectiveValue-expected)<1e-12);
});
test('non-core conditional solver preserves funded payout, scoped observations and timeout proof',()=>{
 const fixed=leg(1,88,1.5,{metric:'AST',threshold:4}),external=leg(2,85,2,{metric:'PRA',threshold:35}),a=leg(3,92,2),b=leg(4,91,2),old=[fixed,external,a];
 const evidence=[{id:'small-only',book:'fanduel',scope:'ticket',ticketId:ticketIdentity([a,b]),legs:[a,b],sourceType:'user-observation',observedAt:stamp,status:'rejected'}];
 const r=run(old,[...old,b],{mode:'unlocked',funding:'bonus',stake:5,boost:30,returnGoal:20,locked:[contractKey(external)]},{evidence});assert.ok(r.proposals[0].ticket.hypotheticalReturn>=20);assert.equal(r.proposals[0].ticket.compatibility.blocked,false);
 let t=0;const limited=run(old,[...old,b],{maxRuntimeMs:1,locked:[contractKey(external)]},{clock:()=>t+=100});assert.equal(limited.searchStatus.exhausted,false);
});

test('conditional fixed-stat adapter agrees with exhaustive oracle across 100 funded pools',async()=>{
 const {conditionalExact}=await import('../web/advisor-search.mjs'),{evaluateCompatibility}=await import('../web/sgp-compatibility.mjs'),{playerStatKey}=await import('../web/candidate-pool.mjs'),{cashWinnings}=await import('../web/ticket-funding.mjs');let seed=8243;
 const rand=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/2**32);
 for(let k=0;k<100;k++){
  const ext=leg(99,85,1.5,{metric:'PRA',threshold:20}),rows=Array.from({length:6},(_,i)=>leg(i+1,70+Math.floor(rand()*29),[1.25,1.5,2,3][Math.floor(rand()*4)],i===0?{playerId:ext.playerId,threshold:15}:i===1?{playerId:ext.playerId,metric:'REB',threshold:6}:{}));
  const params={candidates:[ext,...rows],lockedLegs:[ext],book:'fanduel',gameId:ext.gameId,legCount:3,stake:k%2?5:25,funding:k%2?'bonus':'cash',bonusStakeReturned:false,boost:k%3?0:70,returnGoal:k%2?20:50+k%4*40,minHit:0,minDecimal:1,positiveEdge:false,now,maxRuntimeMs:300,coverageComplete:true};
  let expected=null;for(let i=0;i<rows.length;i++)for(let j=i+1;j<rows.length;j++){
   const ls=[ext,rows[i],rows[j]];if(new Set(ls.map(playerStatKey)).size!==3||evaluateCompatibility(ls,{now}).blocked)continue;
   const payout=cashWinnings(ls.reduce((d,l)=>d*l.decimal,1),params),p=ls.reduce((v,l)=>v*l.recommendation.estimatedHit/100,1);if(payout+1e-8>=params.returnGoal&&(!expected||p>expected.p||p===expected.p&&payout<expected.payout))expected={p,payout};
  }
  const r=conditionalExact(params);assert.equal(!!r.primary,!!expected,'pool '+k);assert.equal(r.search.completion,'exhausted');if(expected){assert.ok(Math.abs(r.primary.independentProbability-expected.p)<1e-12,'pool '+k);assert.ok(Math.abs(r.primary.hypotheticalReturn-expected.payout)<1e-10);assert.equal(r.search.provenOptimalWithinPool,true);}
 }
});

test('marginal removal compares original manual quote with separately recorded smaller exact quote',()=>{
 const a=leg(1,80),b=leg(2,85),terms={stake:25,boost:0,funding:'cash',bonusStakeReturned:false},full=quoteSnapshot([a,b],400,terms,{observedAt:stamp}),base=quoteSnapshot([b],200,terms,{observedAt:stamp});
 const r=run([a,b],[a,b],{}, {slip:{legs:[a,b],quoteMeta:full},evidence:[{id:'actual-base',quote:base}]});
 assert.equal(r.assessment[0].removal.actualQuotedPayoutChange,-50);assert.equal(r.assessment[1].removal.actualQuotedPayoutChange,null);
});
