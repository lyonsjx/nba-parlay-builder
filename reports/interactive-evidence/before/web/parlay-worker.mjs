import {optimizeParlays} from './parlay-optimizer.mjs';
self.onmessage=event=>{
 try{self.postMessage({result:optimizeParlays(event.data)});}
 catch(error){self.postMessage({error:error.message});}
};
