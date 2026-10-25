import {CORE_METRICS} from './candidate-pool.mjs';

// The same two market workers as the original scan. NBA per-player cache locks
// and the provider's shared feed cache still own upstream request throttling.
export async function scanMarkets({games,metrics=CORE_METRICS,fetchBoard,onBoard=()=>{},onProgress=()=>{},isCancelled=()=>false,
 now=Date.now,sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms)),timeoutMs=90000}){
 const tasks=games.filter(g=>g.status!==3).flatMap(game=>metrics.map(metric=>({game,metric})));
 let next=0,completed=0,failed=0;
 onProgress({completed,failed,total:tasks.length});
 const work=async()=>{while(next<tasks.length&&!isCancelled()){
  const task=tasks[next++],deadline=now()+timeoutMs;let ready=false,lastStatus='';
  try{
   while(now()<deadline&&!isCancelled()){
    const data=await fetchBoard(task);
    if(isCancelled())return;
    lastStatus=data.status;
    onBoard(task,data);
    if(data.status==='ready'){ready=true;break;}
    if(data.status!=='loading')break;
    await sleep(1500);
   }
  }catch(error){if(!isCancelled())onBoard(task,{status:'error',error:error.message});}
  if(isCancelled())return;
  if(!ready){
   if(lastStatus==='loading'&&now()>=deadline)onBoard(task,{status:'error',error:'Market loading timed out. Scan again to retry.'});
   failed++;
  }
  completed++;onProgress({completed,failed,total:tasks.length});
 }};
 await Promise.all([work(),work()]);
 return {completed,failed,total:tasks.length,cancelled:isCancelled(),complete:!isCancelled()&&completed===tasks.length&&failed===0};
}
