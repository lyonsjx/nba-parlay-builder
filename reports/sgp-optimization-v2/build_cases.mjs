import fs from 'node:fs';
import {prepare} from '../../web/automatic-optimizer.mjs';
const records=JSON.parse(fs.readFileSync(new URL('./markets.json',import.meta.url))),groups=new Map();
for(const d of records){const k=d.book+':'+d.gameId;if(!groups.has(k))groups.set(k,[]);groups.get(k).push(d);}
const cases=[];
for(const book of ['fanduel','bet365']){
 const sources=[...groups.values()].filter(a=>a[0].book===book).sort((a,b)=>b.reduce((s,d)=>s+d.board.rows.length,0)-a.reduce((s,d)=>s+d.board.rows.length,0));
 for(const records of sources.slice(0,1)){
  const raw=records.flatMap(d=>d.board.rows),game=records[0].board.game;
  const now=Math.max(...raw.map(r=>Date.parse(r.checkedAt||r.updatedAt)).filter(Number.isFinite));
  const settings={book,gameId:game.id,now,maxRuntimeMs:1000};const pool=prepare(raw,settings).eligible.map(e=>e.row);
  const playerStats=new Map();for(const r of pool){const k=r.playerId+':'+r.metric;if(!playerStats.has(k))playerStats.set(k,[]);playerStats.get(k).push(r);}
  const spread=[...playerStats.values()].map(a=>a.sort((a,b)=>b.recommendation.estimatedHit-a.recommendation.estimatedHit));let round=[];
  for(let j=0;round.length<pool.length;j++)for(const a of spread)if(a[j])round.push(a[j]);
  for(const size of [16,36,72])cases.push({name:book+'-'+size,origin:'retained-hox-native',sourceGame:game.id,coverage:'provider completeness unknown',rows:round.slice(0,size),settings});
  cases.push({name:book+'-dense',origin:'retained-hox-native',rows:[...pool].sort((a,b)=>String(a.playerId).localeCompare(String(b.playerId))).slice(0,64),settings:{...settings,returnGoal:125}});
  cases.push({name:book+'-sparse',origin:'retained-hox-native',rows:round.filter((r,i)=>i%3===0).slice(0,50),settings:{...settings,returnGoal:500,hardMinHit:70}});
  cases.push({name:book+'-full',origin:'retained-hox-native',rows:pool,settings});
  cases.push({name:book+'-missing-category',origin:'retained-hox-native',rows:round.filter(r=>r.metric!=='AST').slice(0,50),settings:{...settings,returnGoal:1000,hardMinHit:80}});
 }
}
fs.writeFileSync(new URL('./benchmark-cases.json',import.meta.url),JSON.stringify(cases));console.log(cases.map(c=>[c.name,c.rows.length]));
