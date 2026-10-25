import fs from 'node:fs';import {optimizeExact} from '../../web/exact-optimizer.mjs';
const f=JSON.parse(fs.readFileSync(new URL('../mobile-redesign/fixtures/recorded.json',import.meta.url)));
const candidates=Object.values(f.boards).filter(b=>b.board.book==='fanduel').flatMap(b=>b.board.rows);
for(const legCount of [6,7]){const r=optimizeExact({candidates,book:'fanduel',legCount,boost:70,now:Date.parse('2026-10-23T01:02:00Z')});console.log(JSON.stringify({legCount,status:r.status,search:r.search,probability:r.primary?.independentProbability,payout:r.primary?.totalReturn}));}
