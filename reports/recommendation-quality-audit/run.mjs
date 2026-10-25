import fs from 'node:fs';import crypto from 'node:crypto';import os from 'node:os';
import {runCase} from '../../quality_audit.mjs';
import {contractKey} from '../../web/candidate-pool.mjs';
const here=new URL('./',import.meta.url),protocol=JSON.parse(fs.readFileSync(new URL('protocol.json',here))),source=new URL('../recommendation-replay/cases.json',here),cases=JSON.parse(fs.readFileSync(source));
const hash=v=>crypto.createHash('sha256').update(v).digest('hex');
const records=[];
for(const x of cases){
 const settings={...protocol.settings,book:x.book,gameId:x.gameId,now:Date.parse(x.informationCutoff)};
 const rows=[...x.rows].sort((a,b)=>hash(contractKey(a)).localeCompare(hash(contractKey(b)))).slice(0,16);
 // No wall-clock interruption in the finite exhaustive cohort. Full searches retain real budgets.
 const small=runCase(rows,{...settings,clock:()=>0},true);
 const full=runCase(x.rows,settings),longer=runCase(x.rows,{...settings,maxRuntimeMs:10000});
 const fixedSix=runCase(x.rows,{...settings,minLegs:6,maxLegs:6});
 const noIndividualPenalty=runCase(x.rows,{...settings,preferredHit:1});
 const supportedRows=x.rows.filter(r=>r.recommendation.effectiveGames>=10),supported=runCase(supportedRows,settings);
 const union=[...full.tickets,...longer.tickets,...fixedSix.tickets,...noIndividualPenalty.tickets,...supported.tickets];
 const {strictDominates}=await import('../../quality_audit.mjs');
 const observedDominators=full.primary?union.filter(t=>strictDominates(t,full.primary)).map(t=>t.id):[];
 const record={id:x.id,book:x.book,gameId:x.gameId,gameLabel:x.rows[0]?.gameLabel,slate:x.slate,cutoff:x.informationCutoff,inputHash:x.inputHash,settings,smallRows:rows.map(contractKey),small,full,longer,fixedSix,noIndividualPenalty,supported,observedDominators:[...new Set(observedDominators)]};
 records.push(record);fs.writeFileSync(new URL('results.json',here),JSON.stringify({version:protocol.version,host:os.hostname(),platform:process.platform,node:process.version,inputSha256:hash(fs.readFileSync(source)),protocolSha256:hash(fs.readFileSync(new URL('protocol.json',here))),outcomesRead:false,records},null,2)+'\n');
 console.log(x.book,x.gameId,'small gap',small.utilityLogGap?.toFixed(6),'full',full.status,'longer',longer.status,'legs',full.primary?.legCount,'dominated',observedDominators.length);
}
