import {simulate,grade,distributions} from './game-lab-engine.mjs';
let result=null,input=null,token=0,cache=new Map();
self.onmessage=async({data:d})=>{
 if(d.type==='cancel'){token++;return;}
 const id=d.id;
 try{
  if(d.type==='run'){
   const own=++token,key=JSON.stringify([d.input.inputKey,d.input.modelSha256,d.n,d.seed]);input=d.input;
   if(cache.has(key)){result=cache.get(key);self.postMessage({type:'ready',id,n:result.n,durationMs:0,cached:true});return;}
   const r=await simulate(input,{n:d.n,seed:d.seed,cancelled:()=>own!==token,onProgress:value=>self.postMessage({type:'progress',id,value})});if(own!==token)return;result=r;cache.set(key,r);while(cache.size>2)cache.delete(cache.keys().next().value);self.postMessage({type:'ready',id,n:r.n,durationMs:r.durationMs,cached:false});
  }else if(d.type==='analyze'){
   if(!result||!input)throw Error('Run the selected game first');
   const tickets=d.tickets.map(t=>({name:t.name,legs:t.legs,analysis:grade(input,result,t.legs)})),distribution=distributions(result,d.player,d.metric);self.postMessage({type:'analysis',id,request:d.request,tickets,distribution,player:d.player,metric:d.metric});
  }
 }catch(e){self.postMessage({type:'error',id,message:e.message});}
};
