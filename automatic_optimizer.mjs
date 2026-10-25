import {optimizeAutomatic,integerProblem} from './web/automatic-optimizer.mjs';
import {latestExactQuote,checkExactQuote} from './web/sgp-pricing.mjs';
import {evaluateCompatibility} from './web/sgp-compatibility.mjs';
let raw='';for await(const part of process.stdin){raw+=part;if(Buffer.byteLength(raw)>16*1024*1024)throw Error('Input too large');}
const p=JSON.parse(raw);let result;
if(p.operation==='slate'){
 const deadline=performance.now()+p.maxRuntimeMs;
 for(let i=0;i<p.games.length;i++){
  const g=p.games[i];process.stdout.write(JSON.stringify({type:'progress',gameId:g.settings.gameId,completed:i,total:p.games.length})+'\n');
  const budget=Math.max(1,Math.floor(Math.min(1000,(deadline-performance.now())/(p.games.length-i)*.85)));
  try{const result=optimizeAutomatic(g.rows,{...g.settings,maxRuntimeMs:budget});
   result.roles={target:result.bestTarget?.id||null,probability:result.highestProbability?.id||null};
   delete result.byLegCount;delete result.bestTarget;delete result.highestProbability;delete result.settings;
   process.stdout.write(JSON.stringify({type:'game',key:g.key,result})+'\n');}
  catch(error){process.stdout.write(JSON.stringify({type:'game',key:g.key,result:{status:'data-unavailable',primary:null,alternatives:[],error:String(error.message),search:{proven:false,timedOut:false}}})+'\n');}
 }
 // Wait for pipe backpressure: immediate exit truncates large native slates.
 await new Promise(resolve=>process.stdout.write(JSON.stringify({type:'complete'})+'\n',resolve));process.exit(0);
}
else if(p.operation==='checked-quote'){const quote=latestExactQuote(p.evidence,p.legs,p.settings,{now:p.now});result={quote,check:checkExactQuote(quote,p.legs,p.settings,{now:p.now}),compatibility:evaluateCompatibility(p.legs,{book:p.settings.book,evidence:p.evidence,now:p.now})};}
else result=p.operation==='integer-problem'?integerProblem(p.rows,p.settings):optimizeAutomatic(p.rows,p.settings,p.algorithm||'supported');
process.stdout.write(JSON.stringify(result));
