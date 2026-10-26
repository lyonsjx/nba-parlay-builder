// Selected-game research-free comparison. Reuses the production interactive
// candidate/compatibility preparation; never changes a marginal probability.
import {prepare,preferenceTerms} from './automatic-optimizer.mjs';
import {contractKey,ticketIdentity} from './candidate-pool.mjs';
import {americanOdds} from './points-math.mjs';
import {evaluateCompatibility} from './sgp-compatibility.mjs';
import {cashWinnings} from './ticket-funding.mjs';
export const LAB_VERSION='selected-game-frontier-v1';
const EPS=1e-11;
export function labSettings(input){
 const c={minimumReturn:100,higherPayoutMinProbability:10,...input};
 for(const [k,lo,hi] of [['minimumReturn',.01,1e7],['higherPayoutMinProbability',0,100]])if(!Number.isFinite(c[k])||c[k]<lo||c[k]>hi)throw Error('Invalid '+k);
 return c;
}
export function payout(decimal,c){return c.promotion?c.stake*decimal+Math.min(c.stake*(decimal-1)*c.boost/100,c.promotion.bonusCap??Infinity):cashWinnings(decimal,c);}
export function dominates(a,b){return a.probability>=b.probability-EPS&&a.returned>=b.returned-1e-8&&(a.probability>b.probability+EPS||a.returned>b.returned+1e-8);}
export function nonDominated(tickets){return tickets.filter((t,i,a)=>a.findIndex(x=>x.id===t.id)===i&&!a.some(x=>x!==t&&dominates(x,t))).sort((a,b)=>a.returned-b.returned||b.probability-a.probability||a.id.localeCompare(b.id));}
// No reward beyond the target. Below it, a 1% payout gain must offset its
// configured targetStrength% probability cost. Individual preference stays soft.
export function balanceScore(t,c){return Math.log(t.probability)+t.preferencePenalty+c.targetStrength*Math.min(0,Math.log(t.returned/c.returnGoal));}
export function chooseRecommendations(frontier,c){
 const sorted=[...frontier].sort((a,b)=>balanceScore(b,c)-balanceScore(a,c)||b.probability-a.probability||Math.abs(a.targetDifference)-Math.abs(b.targetDifference)||a.id.localeCompare(b.id));
 const balanced=sorted[0];if(!balanced)return [];
 const out=[{role:'balanced',ticket:balanced}];
 const high=frontier.filter(t=>t.id!==balanced.id&&t.returned+1e-8>=c.minimumReturn&&t.probability>=balanced.probability+.01).sort((a,b)=>b.probability-a.probability||b.returned-a.returned)[0];
 if(high)out.push({role:'higher-probability',ticket:high});
 const upside=frontier.filter(t=>!out.some(x=>x.ticket.id===t.id)&&t.returned>=Math.max(c.returnGoal*1.5,balanced.returned*1.2)-1e-8&&t.probability>=c.higherPayoutMinProbability/100).sort((a,b)=>b.probability-a.probability||a.returned-b.returned)[0];
 if(upside)out.push({role:'higher-payout',ticket:upside});
 return out;
}
function dp(groups,K,weight){const n=groups.length,d=Array.from({length:n+1},()=>Array(K+1).fill(-Infinity));d[n][0]=0;for(let i=n-1;i>=0;i--){d[i][0]=0;const w=Math.max(...groups[i].map(weight));for(let k=1;k<=K;k++)d[i][k]=Math.max(d[i+1][k],w+d[i+1][k-1]);}return d;}
export function optimizeFrontier(rows,input={},algorithm='bounded',checkpoint=null){
 const started=performance.now(),clock=input.clock||(()=>performance.now()),begin=clock();
 const {c,now,locked,groups,compat,removed,eligible}=prepare(rows,labSettings(input));
 const K=c.maxLegs-locked.length,N=groups.length;
 // A bounded, declared grid: no claim to enumerate the continuous frontier.
 const thresholds=[c.stake*1.01,c.minimumReturn,...[.25,.375,.5,.625,.75,.875,1,1.125,1.25,1.5,2,3,4].map(x=>x*c.returnGoal)].filter(x=>x>0).sort((a,b)=>a-b).filter((x,i,a)=>!i||Math.abs(x-a[i-1])>1e-8);
 const minD=thresholds.map(r=>preferenceTerms({...c,returnGoal:r}).logTarget),best=thresholds.map(()=>null);
 const mus=[0,.125,.25,.5,.75,1,2,4],tables=mus.map(mu=>dp(groups,K,e=>e.lp+mu*e.ld)),odds=dp(groups,K,e=>e.ld);
 const selected=[...locked],chosen=locked.map(e=>e.row);let nodes=0,pruned=0,feasible=0,timedOut=false;
 const lp0=locked.reduce((s,e)=>s+e.lp,0),d0=locked.reduce((s,e)=>s+e.ld,0);
 function summarize(lp,d){const legs=selected.map(e=>e.row).sort((a,b)=>contractKey(a).localeCompare(contractKey(b))),decimal=Math.exp(d),returned=payout(decimal,c),penalty=selected.reduce((s,e)=>s+e.penalty,0)/selected.length;return {id:ticketIdentity(legs),legs,legCount:legs.length,probability:Math.exp(lp),meanProbability:Math.exp(lp),decimal,american:americanOdds(decimal),returned,hypotheticalReturn:returned,targetDifference:returned-c.returnGoal,targetMet:returned+1e-8>=c.returnGoal,preferencePenalty:penalty,evidenceQuality:selected.reduce((s,e)=>s+e.quality,0),unverifiedConcerns:legs.reduce((s,l,i)=>s+legs.slice(i+1).filter(r=>r.playerId===l.playerId).length,0),pricing:'hypothetical-multiplied',model:'independence',funding:c.funding,compatibility:evaluateCompatibility(legs,{book:c.book,evidence:c.evidence||[],now})};}
 function consider(lp,d){
  if(c.promotion&&(Math.exp(d)+1e-10<c.promotion.minOdds||c.promotion.maxOdds!=null&&Math.exp(d)>c.promotion.maxOdds+1e-10)||compat.blocked(chosen,true))return;
  feasible++;const p=Math.exp(lp),returned=payout(Math.exp(d),c);let t;
  for(let j=0;j<thresholds.length;j++)if(returned+1e-8>=thresholds[j]&&(!best[j]||p>best[j].probability+EPS||Math.abs(p-best[j].probability)<=EPS&&returned>=best[j].returned-1e-8)){
   t??=summarize(lp,d);if(!best[j]||p>best[j].probability+EPS||returned>best[j].returned+1e-8||Math.abs(returned-best[j].returned)<=1e-8&&(t.evidenceQuality>best[j].evidenceQuality||t.evidenceQuality===best[j].evidenceQuality&&t.id<best[j].id))best[j]=t;
  }
 }
 // Suffix support optima seed good feasible incumbents before bounded search.
 seed:for(let j=0;j<mus.length;j++)for(let count=Math.max(c.minLegs,locked.length);count<=c.maxLegs;count++){
  let k=count-locked.length;if(k>N)continue;
  for(let i=0;i<N&&k;i++){const weight=e=>e.lp+mus[j]*e.ld,e=groups[i].reduce((a,b)=>weight(a)>=weight(b)?a:b);if(weight(e)+tables[j][i+1][k-1]>=tables[j][i][k]-EPS){selected.push(e);chosen.push(e.row);k--;}}
  if(!k&&!compat.blocked(chosen,false))consider(selected.reduce((s,e)=>s+e.lp,0),selected.reduce((s,e)=>s+e.ld,0));selected.length=locked.length;chosen.length=locked.length;
  if(clock()-begin>=c.maxRuntimeMs){timedOut=true;break seed;}
 }
 // Publish only validated feasible incumbents; a checkpoint never proves optimality.
 if(typeof checkpoint==='function')checkpoint(result(true));
 function visit(i,lp,d){
  if((nodes++&63)===0&&clock()-begin>=c.maxRuntimeMs){timedOut=true;return;}
  const count=selected.length;if(count>=c.minLegs)consider(lp,d);if(count>=c.maxLegs||i>=N)return;
  if(algorithm!=='exhaustive'){
   let useful=false;
   for(let n=Math.max(count+1,c.minLegs);n<=c.maxLegs&&!useful;n++){
    const k=n-count;if(k>N-i)continue;
    for(let j=0;j<thresholds.length;j++){
     if(d+odds[i][k]+1e-10<minD[j])continue;
     const upper=Math.min(...mus.map((mu,m)=>lp+mu*(d-minD[j])+tables[m][i][k]));
     if(!best[j]||upper>=Math.log(best[j].probability)-EPS){useful=true;break;}
    }
   }
   if(!useful){pruned++;return;}
  }
  for(let j=i;j<N&&!timedOut;j++){
   if(count+N-j<c.minLegs)break;
   for(const e of groups[j]){selected.push(e);chosen.push(e.row);if(!compat.blocked(chosen,false))visit(j+1,lp+e.lp,d+e.ld);else pruned++;selected.pop();chosen.pop();if(timedOut)break;}
  }
 }
 if(!timedOut)visit(0,lp0,d0);
 return result(timedOut);
 function result(partial){
 const frontier=nonDominated(best.filter(Boolean));for(const t of frontier){t.logScore=balanceScore(t,c);t.score=Math.exp(t.logScore);}
 const recommendations=chooseRecommendations(frontier,c),primary=recommendations[0]?.ticket||null;
 return {version:LAB_VERSION,status:partial?'timed-out':primary?'completed':'no-valid-ticket',primary,alternatives:frontier.filter(t=>t.id!==primary?.id),recommendations:recommendations.map(({role,ticket})=>({role,ticketId:ticket.id})),frontier:frontier.map(t=>t.id),thresholdResults:thresholds.map((minimumReturn,i)=>({minimumReturn,ticketId:best[i]?.id||null,proven:!partial})),diagnostics:{received:rows.length,eligible:eligible.length,groups:N+locked.length,removed},search:{proven:!partial,balancedProvenOptimal:false,frontierComplete:false,timedOut:partial,nodes,pruned,observedFeasibleTickets:feasible,elapsedMs:performance.now()-started,scope:'Maximum mean independence probability at each declared payout threshold within received valid selected-game offers. Balanced is best preference among sampled non-dominated tickets, not a globally proven utility optimum.'},assumptions:'Hypothetical multiplied prices; actual exact-ticket quotes required. No calibrated joint uncertainty interval. Evidence and marginal intervals are descriptive.'};
}
}
