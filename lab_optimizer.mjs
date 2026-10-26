import {writeSync} from 'node:fs';
import {optimizeFrontier} from './web/lab-frontier.mjs';
let raw='';for await(const chunk of process.stdin){raw+=chunk;if(Buffer.byteLength(raw)>16*1024*1024)throw Error('Input exceeds 16MiB');}
const {rows,settings}=JSON.parse(raw);
const streaming=process.env.COURTSIDE_LAB_PROGRESS==='1';
const emit=(type,result)=>{
 const data=Buffer.from(JSON.stringify({type,result})+'\n'),pause=new Int32Array(new SharedArrayBuffer(4));
 for(let offset=0;offset<data.length;){try{offset+=writeSync(1,data,offset,data.length-offset);}catch(e){if(e.code!=='EAGAIN')throw e;Atomics.wait(pause,0,0,2);}}
};
const result=optimizeFrontier(rows,settings,'bounded',streaming?r=>emit('checkpoint',r):null);
if(streaming)emit('result',result);else process.stdout.write(JSON.stringify(result));
