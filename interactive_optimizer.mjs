// Fixed, private Node entry point. No caller-controlled executable or module path.
import fs from 'node:fs';
import {evaluateCompatibility} from './web/sgp-compatibility.mjs';
import {optimizeExact} from './web/exact-optimizer.mjs';
try{
 const raw=fs.readFileSync(0,'utf8');if(raw.length>16*1024*1024)throw new Error('Interactive market input exceeds limit');
 const {operation,candidates,legs,...params}=JSON.parse(raw);const result=operation==='compatibility'?evaluateCompatibility(legs,params):optimizeExact({...params,candidates});
 process.stdout.write(JSON.stringify(result));
}catch(error){process.stderr.write(String(error.message).slice(0,500));process.exitCode=1;}
