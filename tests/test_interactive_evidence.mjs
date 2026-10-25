import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {interactiveEvidence,rankLegs,confidenceScore} from '../web/interactive-evidence.mjs';
import {optimizeExact} from '../web/exact-optimizer.mjs';
import {candidateDiagnostics} from '../web/exact-candidates.mjs';
import {evidenceNotice,failureStatus,selectedMatchupNotice} from '../web/parlay-lab.js';
const now=Date.parse('2026-10-23T19:41:51.553784Z');
function leg(id,p=80,lower=65,extra={}){
 const {recommendation={},...other}=extra;
 return {id,book:'fanduel',gameId:'0022600099',gameLabel:'CHI @ MIL',playerId:String(id),name:'Player '+id,team:'CHI',metric:'PTS',threshold:10,american:100,decimal:2,gameStatus:1,startsAt:'2026-10-24T00:00:00Z',checkedAt:new Date(now).toISOString(),...other,
 recommendation:{status:'ready',eligible:true,estimatedHit:p,lower,upper:99,edge:p-50,current:{hits:8,n:10},prior:{hits:16,n:20},priorGames:20,effectiveGames:30,...recommendation}};
}
const options={book:'fanduel',gameId:'0022600099',legCount:1,returnGoal:40,now,secondary:false};
const thin={current:{hits:1,n:1},prior:{hits:0,n:0},priorGames:0,effectiveGames:1};
test('cutoff notice shows the Eastern schedule time and distinguishes pregame estimates from live totals',()=>{
 const game={startsAt:'2026-10-23T20:00:00Z',status:1,away:{abbreviation:'CHI'},home:{abbreviation:'MIL'}};
 assert.equal(selectedMatchupNotice(game,now),'');
 assert.match(selectedMatchupNotice(game,Date.parse('2026-10-23T20:07:00Z')),/4:00.*ET/);
 assert.match(selectedMatchupNotice({...game,status:2},now),/do not model current totals or remaining minutes/);
 assert.equal(selectedMatchupNotice(null,now),'');
});
test('one successful appearance is not automatic evidence, even with a 75% mean and large apparent edge',()=>{
 const r=leg(1,75,22.85198,{recommendation:thin});assert.equal(interactiveEvidence(r).supported,false);
 assert.equal(rankLegs([r],{now}).length,0);assert.equal(optimizeExact({...options,candidates:[r],minHit:0,positiveEdge:false}).primary,null);
 assert.equal(candidateDiagnostics([r],{book:'fanduel',now}).diagnostics.independentExclusions.historySupport,1);
});
test('support floor follows effective appearances, including the role-change discount',()=>{
 for(const [current,prior,expected] of [[0,10,true],[1,9,true],[1,5,false],[4,5,false],[5,5,true],[9,0,false],[10,0,true]]){
  const r=leg(1,80,60,{recommendation:{current:{hits:current,n:current},prior:{hits:20,n:40},priorGames:prior,effectiveGames:current+prior}});
  assert.equal(interactiveEvidence(r).supported,expected,`${current}+${prior}`);
 }
});
test('missing, malformed or contradictory sample support fails closed',()=>{
 for(const changes of [{current:undefined},{prior:undefined},{priorGames:undefined},{priorGames:21},{effectiveGames:1},{effectiveGames:'30'},{current:{hits:11,n:10}},{prior:{hits:1,n:1},priorGames:20},{lower:NaN},{lower:81},{lower:0}]){
  assert.equal(interactiveEvidence(leg(1,80,65,{recommendation:changes})).supported,false,JSON.stringify(changes));
 }
});
test('primary maximizes mean while lower score remains a secondary heuristic',()=>{
 const optimistic=leg(1,95,50),supported=leg(2,85,75);
 const r=optimizeExact({...options,candidates:[optimistic,supported]});assert.equal(r.primary.legs[0].id,1);
 assert.equal(r.primary.independentProbability,.95);assert.equal(r.search.objectiveValue,.95);
 assert.equal(r.search.scoreUpperBound,.95);assert.equal(r.search.absoluteScoreGap,0);assert.equal(r.search.provenOptimal,true);
 assert.match(r.search.objective,/mean probabilities/);assert.match(r.warnings.join(' '),/not proof of the highest real win probability/);
});
test('equal uncertainty and mean estimates prefer the smaller return that still reaches the minimum',()=>{
 const near=leg(1,80,65,{american:-100,decimal:2}),excess=leg(2,80,65,{american:180,decimal:2.8});
 for(const rows of [[near,excess],[excess,near]])assert.equal(optimizeExact({...options,candidates:rows}).primary.legs[0].id,1);
 assert.equal(optimizeExact({...options,returnGoal:60,candidates:[near,excess]}).primary.legs[0].id,2);
});
test('lower-estimate ties first prefer higher mean before the payout tie-breaker',()=>{
 const a=leg(1,80,65),b=leg(2,85,65,{american:180,decimal:2.8});
 assert.equal(optimizeExact({...options,candidates:[a,b]}).primary.legs[0].id,2);
});
test('suggestions use lower estimates, cap payout credit, and keep thin lines manually selectable without mutating them',()=>{
 const a=leg(1,95,50),b=leg(2,85,75),c=leg(3,75,22,{recommendation:thin});const rows=[a,b,c],before=JSON.stringify(rows);
 assert.deepEqual(rankLegs(rows,{now,payoutPace:1.5}).map(r=>r.id),[2,1]);
 assert.equal(c.decimal,2);assert.equal(c.recommendation.eligible,true);assert.equal(JSON.stringify(rows),before);
 const short=leg(4,85,74,{american:-400,decimal:1.25}),stretch=leg(5,85,65,{american:500,decimal:6});
 assert.equal(rankLegs([short,stretch],{now,payoutPace:1.25})[0].id,4);
});
test('mean-hit, price, edge, freshness and selected-game constraints continue to apply',()=>{
 const a=leg(1,69,68),b=leg(2,80,65,{recommendation:{edge:-1}}),c=leg(3,80,65,{gameStatus:2}),d=leg(4,80,65,{gameId:'0022600098'});
 assert.equal(optimizeExact({...options,candidates:[a,b,c,d]}).primary,null);
 assert.throws(()=>optimizeExact({...options,candidates:[leg(1,75,22,{recommendation:thin})],lockedLegs:[leg(1)]}),/supported history/);
});
test('recorded Bulls–Bucks replay rejects the forced six-leg ticket and explains the excluded players',()=>{
 const rows=JSON.parse(fs.readFileSync(new URL('../reports/interactive-evidence/chi-mil-snapshot.json',import.meta.url))).map(r=>({...r,id:`${r.gameId}:${r.playerId}:${r.metric}:${r.threshold}`,sourceProvider:'fanlinewire'}));
 const before=JSON.stringify(rows),r=optimizeExact({...options,legCount:6,returnGoal:200,candidates:rows});
 assert.equal(r.primary,null);assert.equal(r.diagnostics.eligible,3);assert.equal(r.status,'insufficient-candidates');
 const names=r.diagnostics.evidenceExclusions.map(r=>r.name);for(const name of ['Norman Powell','Caleb Wilson','Brayden Burries'])assert.ok(names.includes(name),name);
 assert.match(evidenceNotice(r.diagnostics),/Brayden Burries \(1 effective\)/);
 assert.match(failureStatus({coverageComplete:true,result:r}),/Thin-history lines remain available/);
 assert.equal(JSON.stringify(rows),before);assert.equal(r.search.provenOptimal,false);
});
test('deterministic mean search matches an exhaustive oracle with varying intervals, games, groups, locks and boosts',()=>{
 let seed=310;const random=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/2**32);
 for(let trial=0;trial<100;trial++){
  const rows=Array.from({length:9},(_,i)=>leg(i+1,75+Math.floor(random()*20),30+Math.floor(random()*40),{playerId:String(Math.floor(i/2)+1),threshold:10+i%2*5,gameId:i<7?'0022600099':'0022600098',american:[-200,-100,100,200][i%4]}));
  const o={...options,legCount:1+trial%3,boost:trial%2?70:0,returnGoal:40+trial%7*20,...(trial%5===0?{lockedLegs:[rows[0]]}:{})};
  const valid=candidateDiagnostics(rows,{book:o.book,now}).candidates.filter(r=>r.gameId===o.gameId);let best=-1;
  function enumerate(at,chosen){if(chosen.length===o.legCount){if(new Set(chosen.map(r=>r.playerId)).size!==chosen.length||(o.lockedLegs||[]).some(l=>!chosen.some(r=>r.id===l.id)))return;
   const dec=chosen.reduce((v,r)=>v*(r.american>0?1+r.american/100:1+100/-r.american),1),ret=25*(1+(dec-1)*(1+o.boost/100));
   if(ret+1e-8>=o.returnGoal)best=Math.max(best,chosen.reduce((p,r)=>p*r.recommendation.estimatedHit/100,1));return;}
   for(let i=at;i<valid.length;i++)enumerate(i+1,[...chosen,valid[i]]);}
  enumerate(0,[]);const r=optimizeExact({...o,candidates:rows});assert.equal(!!r.primary,best>=0,'trial '+trial);
  if(r.primary)assert.ok(Math.abs(r.search.objectiveValue-best)<1e-14,'score '+trial);
 }
});
