import {optimizeExact} from '../../web/exact-optimizer.mjs';
import {optimizeParlays} from '../../web/parlay-optimizer.mjs';
import {candidateDiagnostics} from '../../web/exact-candidates.mjs';
import {spawnSync} from 'node:child_process';
import fs from 'node:fs';
const now=Date.parse('2026-10-23T16:00:00Z');
export function pool(count,seed=823){let state=seed;const random=()=>((state=Math.imul(state,1664525)+1013904223>>>0)/2**32);return Array.from({length:count},(_,i)=>{const d=[1.25,1.4,1.5,1.8,2,2.5][Math.floor(random()*6)],p=70+random()*27;return {id:String(i),book:'fanduel',gameId:'0022600007',gameLabel:'DEN @ OKC',playerId:String(100+Math.floor(i/4)),name:'Player '+Math.floor(i/4),metric:['PTS','REB','AST','FG3M'][i%4],threshold:i%4===0?10:i%4===3?1:4,team:i%2?'DEN':'OKC',american:d>=2?Math.round((d-1)*100):-Math.round(100/(d-1)),startsAt:'2026-10-24T01:00:00Z',gameStatus:1,checkedAt:new Date(now).toISOString(),recommendation:{status:'ready',eligible:true,estimatedHit:p,lower:p-10-random()*15,upper:99,edge:3,current:{hits:8,n:10},prior:{hits:16,n:20},priorGames:20,effectiveGames:30}};});}
export const config={book:'fanduel',gameId:'0022600007',stake:25,returnGoal:200,legCount:6,minHit:70,minDecimal:1.2,positiveEdge:true,now,secondary:false};
if(process.argv[2]==='child'){
 const input=JSON.parse(fs.readFileSync(0,'utf8')),rows=candidateDiagnostics(input.rows,input.config).candidates,start=performance.now();
 const result=input.engine==='exact'?optimizeExact({...input.config,candidates:rows}):optimizeParlays({...input.config,candidates:rows,poolLimit:input.poolLimit||80,beamWidth:input.beamWidth||160});
 const ticket=input.engine==='exact'?result.primary:result.objectives.hitProbability[0];
 process.stdout.write(JSON.stringify({engine:input.engine,inputCandidates:input.rows.length,eligibleCandidates:rows.length,durationMs:performance.now()-start,peakRssKiB:process.resourceUsage().maxRSS,heapUsedBytes:process.memoryUsage().heapUsed,objective:ticket?.independentProbability??null,ticketId:ticket?.id??null,proof:input.engine==='exact'?result.search.certification:'approximate',search:result.search}));
}else if(process.argv[2]==='run'){
 const results=[];
 for(const scenario of [{count:24},{count:80},{count:160},{count:320},{count:40,seed:2,returnGoal:250,label:'prior-beam-misses-optimum'},{count:160,returnGoal:2000,label:'constrained-payout'},{count:120,label:'tied-frontier-time-limit',runtime:100,tied:true}]){
  const count=scenario.count,rows=pool(count,scenario.seed||823);if(scenario.tied)rows.forEach((r,i)=>{r.playerId=String(100+Math.floor(i/2));r.metric='PTS';r.threshold=i%2?15:10;r.american=i%2?100:-400;r.recommendation.estimatedHit=i%2?80:90;r.recommendation.lower=i%2?65:75;});const settings={...config,returnGoal:scenario.returnGoal||config.returnGoal,maxRuntimeMs:scenario.runtime||10000},runs=['exact','beam'].map(engine=>{const p=spawnSync(process.execPath,['--max-old-space-size=192',import.meta.filename,'child'],{input:JSON.stringify({engine,rows,config:settings}),encoding:'utf8',timeout:20000,maxBuffer:2e6});if(p.status!==0)throw new Error(p.stderr);return JSON.parse(p.stdout);});
  results.push({scenario:scenario.label||'synthetic-'+count,candidateCount:count,configuration:settings,runs,objectiveDifference:runs[0].objective-runs[1].objective});
 }
 console.log(JSON.stringify({host:process.platform,architecture:process.arch,configuration:config,notes:['Same filtered candidate observations for both algorithms.','Legacy beam uses its prior 80-candidate cap and 160-state width; exact uses no cap.','Peak RSS includes a fresh Node process and all imported modules. Times are single runs, not latency distributions.','No live provider requests. Synthetic pools are stress/algorithm benchmarks, not real predictive performance.'],results},null,2));
}
