import fs from 'node:fs';
import {optimizeBoost,boostQuote} from './web/slate-boost-math.mjs';
import {evaluateCompatibility} from './web/sgp-compatibility.mjs';
import {quoteSnapshot} from './web/sgp-pricing.mjs';
try{
 const raw=fs.readFileSync(0,'utf8');if(raw.length>16*1024*1024)throw new Error('Boost snapshot exceeds memory limit');
 const p=JSON.parse(raw);let result;
 if(p.operation==='quote-check')result=boostQuote(p.quote,p.entry,p.promotion,p.now);
 else if(p.operation==='quote'){
  const q={...quoteSnapshot(p.entry.ticket.legs,p.american,{stake:p.promotion.stake,boost:p.promotion.boostPercent,funding:'cash',bonusStakeReturned:false},{observedAt:new Date(p.now).toISOString()}),promotionVersion:p.promotion.version,bonusCap:p.promotion.bonusCap};
  result={quote:q,assessment:boostQuote(q,p.entry,p.promotion,p.now)};
 }else if(p.operation==='compatibility')result=evaluateCompatibility(p.legs,{book:p.book,evidence:p.evidence,now:p.now});
 else result=optimizeBoost(p);
 process.stdout.write(JSON.stringify(result));
}catch(e){process.stderr.write(String(e.message).slice(0,500));process.exitCode=1;}
