// Fixed private advisor process. The exact optimizer and probability models are imported unchanged.
import fs from 'node:fs';
import {analyzeSlip} from './web/betslip-advisor.mjs';
try{const raw=fs.readFileSync(0,'utf8');if(raw.length>16*1024*1024)throw new Error('Advisor snapshot too large');process.stdout.write(JSON.stringify(analyzeSlip(JSON.parse(raw))));}
catch(e){process.stderr.write(String(e.message).slice(0,500));process.exitCode=1;}
