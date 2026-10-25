import {analyzeSlip} from './betslip-advisor.mjs';
self.onmessage=({data})=>{
 try{const result=analyzeSlip(data);self.postMessage({result});}catch(e){self.postMessage({error:e.message});}
};
