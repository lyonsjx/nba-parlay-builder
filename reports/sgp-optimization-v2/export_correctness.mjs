import fs from 'node:fs';import {integerProblem,optimizeAutomatic} from '../../web/automatic-optimizer.mjs';
const now=Date.parse('2026-10-24T18:00:00Z'),cases=[];
for(let seed=0;seed<12;seed++){
 let s=seed+1;const random=()=>((s=Math.imul(s,1664525)+1013904223>>>0)/2**32);
 const rows=Array.from({length:10},(_,i)=>({id:'s'+i,book:'fanduel',gameId:'0022600106',playerId:String(100+Math.floor(i/2)),name:'Synthetic '+i,metric:i%2?'FG3M':'PTS',threshold:i%2?2:10,american:-100-Math.round(random()*1000),gameStatus:1,startsAt:'2026-10-25T00:00:00Z',checkedAt:new Date(now).toISOString(),recommendation:{status:'ready',eligible:true,estimatedHit:40+random()*59,lower:20,current:{n:5,hits:4},prior:{n:40,hits:30},priorGames:20,effectiveGames:25}}));
 const settings={book:'fanduel',now,returnGoal:[50,125,200,500][seed%4],maxRuntimeMs:30000};const reference=optimizeAutomatic(rows,settings,'exhaustive');cases.push({name:'synthetic-'+seed,problem:integerProblem(rows,settings),reference:{keys:reference.primary?.legs.map(l=>integerProblem([l],settings).rows[0].key).sort(),logScore:reference.primary?.logScore,legCount:reference.primary?.legCount}});
}
const tie=structuredClone(cases[0].problem.rows.map(r=>r.row));for(const r of tie){r.playerId=r.id.slice(1);r.metric='REB';r.recommendation.estimatedHit=80;r.american=-150;}const settings={book:'fanduel',now,maxRuntimeMs:30000};const ref=optimizeAutomatic(tie,settings,'exhaustive');cases.push({name:'exact-ties',problem:integerProblem(tie,settings),reference:{keys:integerProblem(ref.primary.legs,settings).rows.map(r=>r.key).sort(),logScore:ref.primary.logScore,legCount:ref.primary.legCount}});
fs.writeFileSync(new URL('./integer-correctness-cases.json',import.meta.url),JSON.stringify(cases));
