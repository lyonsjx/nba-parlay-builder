// Node adapter around the exact production candidate pool and optimizer.
import fs from 'node:fs';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import {aggregateCandidates,contractKey,playerStatKey,ticketIdentity} from './web/candidate-pool.mjs';
import {optimizeParlays} from './web/parlay-optimizer.mjs';
import {collectionTickets} from './web/shadow-client.js';

export function researchTickets(input){
 const {boards,games,settings,season,seasonType,now}=input;
 const pool=aggregateCandidates(boards,{games,season,seasonType,book:settings.book,minHit:settings.minHit,minDecimal:settings.minDecimal,now});
 const params={...settings,candidates:pool.candidates,lockedLegs:[],actualQuote:null,now};
 const result=optimizeParlays(params);
 const main=collectionTickets(result);
 // Objective winners are retained before displayed alternatives and bottom-hash
 // samples. The production result and objective order themselves never change.
 const order=t=>(t.groups.includes('objective')?0:t.groups.includes('displayed')?1:2);
 const objectiveCount=main.filter(t=>t.groups.includes('objective')).length;
 const samples=main.filter(t=>t.groups.includes('sample')&&!t.groups.includes('displayed')&&!t.groups.includes('objective'))
  .slice(0,Math.min(settings.researchSampleLimit,Math.max(0,settings.ticketsPerSize-objectiveCount)));
 const selected=[...main.filter(t=>!t.groups.includes('sample')).sort((a,b)=>order(a)-order(b)||ticketIdentity(a.legs).localeCompare(ticketIdentity(b.legs))).slice(0,settings.ticketsPerSize-samples.length),...samples];
 const seen=new Set(selected.map(t=>ticketIdentity(t.legs))),diverse=[];
 const scenarios=[];
 for(const game of [...games].sort((a,b)=>a.id.localeCompare(b.id)))scenarios.push({name:'same-game:'+game.id,candidates:pool.candidates.filter(r=>r.gameId===game.id)});
 const players=new Map();for(const leg of pool.candidates){const k=leg.gameId+':'+leg.playerId;if(!players.has(k))players.set(k,new Map());players.get(k).set(leg.metric,leg);}
 const repeated=[...players.entries()].sort(([a],[b])=>a.localeCompare(b)).find(([,stats])=>stats.size>=2);
 if(repeated&&settings.legCount>=2)scenarios.unshift({name:'same-player-multiple-stats',candidates:pool.candidates,lockedLegs:[...repeated[1].values()].sort((a,b)=>contractKey(a).localeCompare(contractKey(b))).slice(0,2)});
 for(const scenario of scenarios){
  if(diverse.length>=settings.diversityLimit)break;
  if(scenario.candidates.length<settings.legCount)continue;
  const scoped=optimizeParlays({...params,...scenario,researchSampleLimit:0});
  for(const ticket of scoped.alternatives){
   if(diverse.length>=settings.diversityLimit)break;
   if(seen.has(ticket.id))continue;seen.add(ticket.id);
   const compact=collectionTickets({...scoped,alternatives:[ticket],objectives:{},researchSample:[]})[0];
   diverse.push({...compact,groups:['diversity'],objectives:[],diversityStructure:scenario.name});
  }
 }
 return {tickets:[...selected,...diverse],coverage:pool.coverage,candidateCount:pool.candidates.length,search:result.search,
  status:result.status,goal:result.goal,selected:selected.length,diversity:diverse.length,
  optimizerVersion:result.search.algorithm,optimizerSha256:createHash('sha256').update(fs.readFileSync(new URL('./web/parlay-optimizer.mjs',import.meta.url))).digest('hex'),
  sampling:{...result.sampling,policy:'automated-objectives-displayed-bottom-hash-diversity-v2',diversityLimit:settings.diversityLimit},
  candidatePolicy:'production-aggregateCandidates-v1-with-trusted-NBA-identifiers'};
}
if(process.argv[1]===fileURLToPath(import.meta.url)){
 try{
  const raw=fs.readFileSync(0,'utf8');if(raw.length>16*1024*1024)throw new Error('Research input exceeds limit');
  const input=JSON.parse(raw);const result=input.operation==='optimize'?optimizeParlays(input.input):researchTickets(input);
  process.stdout.write(JSON.stringify(result));
 }catch(error){process.stderr.write(String(error.message).slice(0,500));process.exitCode=1;}
}
