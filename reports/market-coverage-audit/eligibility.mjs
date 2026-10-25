// Offline candidate checks through unchanged production policies; no optimizer/model edits.
import fs from 'node:fs';
import {candidateDiagnostics} from '../../web/exact-candidates.mjs';
import {interactiveEvidence} from '../../web/interactive-evidence.mjs';
const dir=new URL('./',import.meta.url),read=n=>JSON.parse(fs.readFileSync(new URL(n,dir))),write=(n,x)=>fs.writeFileSync(new URL(n,dir),JSON.stringify(x,null,2)+'\n');
const input=read('eligibility-input.json'),p=read('pipeline-counts.json'),recon=read('reconciliation-input.json'),now=Date.parse(input.now),summary=[];
for(const b of input.boards){
 const opts={book:b.book,now,minDecimal:1.2,positiveEdge:true};
 const e70=candidateDiagnostics(b.rows,{...opts,minHit:70}),e80=candidateDiagnostics(b.rows,{...opts,minHit:80});
 for(const r of p.rows.filter(x=>x.gameId===b.game.id&&x.book===b.book&&x.metric===b.metric)){
  const count=rs=>new Set(rs.filter(x=>x.team===r.team).map(x=>x.playerId)).size;
  r.stages.recommendationEligible70=count(e70.candidates);r.stages.recommendationEligible80=count(e80.candidates);r.eligibleMilestones70=e70.candidates.filter(x=>x.team===r.team).length;r.eligibleMilestones80=e80.candidates.filter(x=>x.team===r.team).length;
 }
 for(const r of recon.filter(x=>x.gameId===b.game.id&&x.sportsbook===b.book)){
  r.recommendationEligible70=!!r.recommendationEligible70||e70.candidates.some(x=>x.playerId===r.canonicalNbaId);r.recommendationEligible80=!!r.recommendationEligible80||e80.candidates.some(x=>x.playerId===r.canonicalNbaId);
 }
 summary.push({gameId:b.game.id,book:b.book,metric:b.metric,now:input.now,sourceAt:b.pricesAt,before:{eligible70:e70.candidates.length,eligible80:e80.candidates.length},after:{eligible70:e70.candidates.length,eligible80:e80.candidates.length},diagnostics70:e70.diagnostics,diagnostics80:e80.diagnostics,notice:'Same player identities and probability payloads in the two target matchups; no policy change. Preserved API bet365 prices can be stale, correctly producing zero fresh candidates.'});
}
for(const r of recon)if(r.reachedFrontend&&!r.recommendationEligible70)r.reason='Visible offer; no native contract passes all 70%/1.2×/positive-edge/history/fresh-pregame requirements in retained API phase. See candidate-comparison.json for overlapping exclusions.';
write('pipeline-counts.json',p);write('candidate-comparison.json',summary);
const fields=Object.keys(recon[0]),cell=x=>'"'+String(x??'').replaceAll('"','""')+'"';fs.writeFileSync(new URL('player-reconciliation.csv',dir),fields.map(cell).join(',')+'\n'+recon.map(r=>fields.map(k=>cell(r[k])).join(',')).join('\n')+'\n');
const s=read('sarr-replay-input.json');const e70=candidateDiagnostics(s.rows,{book:'bet365',now:Date.parse(s.now),minHit:70,minDecimal:1.2}),e80=candidateDiagnostics(s.rows,{book:'bet365',now:Date.parse(s.now),minHit:80,minDecimal:1.2});
write('sarr-replay.json',{notice:s.notice,at:s.now,playerId:'1642259',sportsbookName:'Alexandre Sarr',canonicalName:'Alex Sarr',before:{matchedContracts:0,eligibleMilestones70:0,eligibleMilestones80:0},after:{matchedContracts:s.rows.length,eligibleMilestones70:e70.candidates.length,eligibleMilestones80:e80.candidates.length,eligibleGroups70:new Set(e70.candidates.map(r=>r.metric)).size,eligibleGroups80:new Set(e80.candidates.map(r=>r.metric)).size},eligibleContracts70:e70.candidates.map(r=>({metric:r.metric,threshold:r.threshold,american:r.american,estimatedHit:r.recommendation.estimatedHit})),diagnostics70:e70.diagnostics,diagnostics80:e80.diagnostics,exactNewSixOrSevenLegCombinations:null,combinationLimitation:'No coherent fresh full WAS @ CHI counterfactual pool was preserved here. An added supported player/stat group increases available alternatives but does not establish an exact number of feasible payout-qualified compatible SGPs.'});
console.log(JSON.stringify({reconciled:recon.length,sarrEligible70:e70.candidates.length,sarrEligible80:e80.candidates.length}));
