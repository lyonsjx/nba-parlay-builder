import {optimizeFrontier} from './web/lab-frontier.mjs';
let raw='';for await(const chunk of process.stdin){raw+=chunk;if(Buffer.byteLength(raw)>16*1024*1024)throw Error('Input exceeds 16MiB');}
const {rows,settings}=JSON.parse(raw);process.stdout.write(JSON.stringify(optimizeFrontier(rows,settings)));
