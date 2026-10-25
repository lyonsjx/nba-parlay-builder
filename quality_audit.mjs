// Offline research only. Production never imports this module.
import {prepare} from './web/automatic-optimizer.mjs';
import {optimizeFrontier} from './web/lab-frontier.mjs';
import {contractKey,ticketIdentity} from './web/candidate-pool.mjs';
import {evaluateCompatibility} from './web/sgp-compatibility.mjs';
import {interactiveEvidence} from './web/interactive-evidence.mjs';

export function independentDecimal(l){
 const a=l.american;
 if(!Number.isInteger(a)||Math.abs(a)<100)throw Error('Invalid American price');
 const d=a>0?1+a/100:1-100/a;
 if(l.book!=='bet365')return d;
 const exact=l.decimal,back=exact>=2?(exact-1)*100:-100/(exact-1);
 if(!Number.isFinite(exact)||exact<=1||Math.abs(back-a)>.500001)throw Error('Inconsistent decimal price');
 return exact;
}
export function independentTicket(legs,c){
 const probability=legs.reduce((p,l)=>p*l.recommendation.estimatedHit/100,1);
 const decimal=legs.reduce((p,l)=>p*independentDecimal(l),1);
 const profit=c.stake*(decimal-1),bonus=profit*c.boost/100;
 const returned=profit+(c.funding==='cash'||c.bonusStakeReturned?c.stake:0)+Math.min(bonus,c.promotion?.bonusCap??Infinity);
 const preferencePenalty=legs.reduce((p,l)=>p+Math.log(Math.min(1,l.recommendation.estimatedHit/c.preferredHit)),0)/legs.length;
 const logScore=Math.log(probability)+preferencePenalty+c.targetStrength*Math.min(0,Math.log(returned/c.returnGoal));
 return {id:ticketIdentity(legs),keys:legs.map(contractKey).sort(),legCount:legs.length,probability,decimal,returned,preferencePenalty,logScore,targetDifference:returned-c.returnGoal};
}
export function betterUtility(a,b){return !b||a.logScore>b.logScore+1e-11||Math.abs(a.logScore-b.logScore)<=1e-11&&(a.probability>b.probability+1e-11||Math.abs(a.probability-b.probability)<=1e-11&&(Math.abs(a.targetDifference)<Math.abs(b.targetDifference)-1e-8||Math.abs(Math.abs(a.targetDifference)-Math.abs(b.targetDifference))<=1e-8&&a.id<b.id));}
export function strictDominates(a,b){return a.probability>=b.probability-1e-11&&a.returned>=b.returned-1e-8&&(a.probability>b.probability+1e-11||a.returned>b.returned+1e-8);}
export function exhaustiveAudit(rows,input,{limit=20,thresholds=[]}={}){
 if(rows.length>limit)throw Error('Exhaustive audit row limit');
 const {c,eligible,compat}=prepare(rows,input),pool=eligible.map(e=>e.row).sort((a,b)=>contractKey(a).localeCompare(contractKey(b)));
 const locks=new Set((c.lockedLegs||[]).map(contractKey));
 const groups=new Map();for(const r of pool){const k=JSON.stringify([r.gameId,String(r.playerId),r.metric]);if(!groups.has(k))groups.set(k,[]);groups.get(k).push(r);}
 let feasible=0,oracle=null,compatibilityDisagreements=0,frontier=[];const byCount={},thresholdBest=thresholds.map(()=>null),chosen=[];
 // Enumerate group skips/options, without production's DP, bounds or traversal order.
 const gs=[...groups.values()];
 function accept(){
  if(chosen.length<c.minLegs||chosen.length>c.maxLegs||[...locks].some(k=>!chosen.some(l=>contractKey(l)===k)))return;
  const reference=evaluateCompatibility(chosen,{book:c.book,evidence:c.evidence||[],now:c.now}).blocked;
  const compiled=compat.blocked(chosen,true);if(reference!==compiled)compatibilityDisagreements++;
  if(reference)return;
  const t=independentTicket(chosen,c);
  if(c.promotion&&(t.decimal<c.promotion.minOdds-1e-10||c.promotion.maxOdds!=null&&t.decimal>c.promotion.maxOdds+1e-10))return;
  feasible++;if(betterUtility(t,oracle))oracle=t;if(betterUtility(t,byCount[t.legCount]))byCount[t.legCount]=t;
  for(let i=0;i<thresholds.length;i++)if(t.returned>=thresholds[i]-1e-8&&(!thresholdBest[i]||t.probability>thresholdBest[i].probability+1e-11||Math.abs(t.probability-thresholdBest[i].probability)<=1e-11&&t.returned>thresholdBest[i].returned+1e-8))thresholdBest[i]=t;
  if(!frontier.some(x=>strictDominates(x,t))){frontier=frontier.filter(x=>!strictDominates(t,x));frontier.push(t);}
 }
 function visit(i){if(i===gs.length||chosen.length===c.maxLegs){accept();return;}visit(i+1);for(const l of gs[i]){chosen.push(l);visit(i+1);chosen.pop();}}
 visit(0);frontier.sort((a,b)=>a.returned-b.returned||b.probability-a.probability);
 return {eligible:eligible.length,groups:gs.length,feasible,oracle,byCount,frontier,compatibilityDisagreements,thresholdBest};
}
export function ticketAudit(t,rows,input){
 if(!t)return null;
 const c=prepare(rows,input).c,truth=independentTicket(t.legs,c),evidence=t.legs.map(interactiveEvidence);
 const checks={selectedGame:t.legs.every(l=>l.gameId===c.gameId),selectedBook:t.legs.every(l=>l.book===c.book),offeredContracts:t.legs.every(l=>rows.some(r=>contractKey(r)===contractKey(l)&&r.american===l.american&&r.decimal===l.decimal)),uniquePlayerStats:new Set(t.legs.map(l=>JSON.stringify([l.playerId,l.metric]))).size===t.legs.length,compatible:!evaluateCompatibility(t.legs,{book:c.book,evidence:c.evidence||[],now:c.now}).blocked,probability:Math.abs(truth.probability-t.probability)<1e-10,decimal:Math.abs(truth.decimal-t.decimal)<1e-7,return:Math.abs(truth.returned-t.returned)<1e-6,softScore:Math.abs(truth.logScore-t.logScore)<1e-10};
 return {...truth,checks,allChecks:Object.values(checks).every(Boolean),legs:t.legs.map((l,i)=>({key:contractKey(l),name:l.name,metric:l.metric,threshold:l.threshold,american:l.american,decimal:independentDecimal(l),p:l.recommendation.estimatedHit/100,lower:l.recommendation.lower/100,effectiveGames:evidence[i].effectiveGames,supported:evidence[i].supported,roleChanged:l.recommendation.roleChanged,evidence:l.recommendation.evidence,priorWeight:l.recommendation.priorWeight,edge:l.recommendation.edge})),unsupported:t.legs.filter((l,i)=>!evidence[i].supported).length,belowPreferred:t.legs.filter(l=>l.recommendation.estimatedHit<c.preferredHit).length,shortPriced:t.legs.filter(l=>independentDecimal(l)<1.2).length,samePlayerExtras:t.legs.length-new Set(t.legs.map(l=>l.playerId)).size};
}
export function runCase(rows,input,small=false){
 const result=optimizeFrontier(rows,input),tickets=[result.primary,...result.alternatives].filter(Boolean),audited=tickets.map(t=>ticketAudit(t,rows,input));
 const out={status:result.status,search:result.search,diagnostics:result.diagnostics,primary:audited.find(t=>t.id===result.primary?.id)||null,tickets:audited,recommendations:result.recommendations,thresholds:result.thresholdResults};
 if(small){const exact=exhaustiveAudit(rows,input,{thresholds:result.thresholdResults.map(x=>x.minimumReturn)});out.exhaustive=exact;out.dominators=out.primary?exact.frontier.filter(t=>strictDominates(t,out.primary)):[];out.utilityLogGap=out.primary&&exact.oracle?exact.oracle.logScore-out.primary.logScore:null;out.thresholdFailures=result.thresholdResults.flatMap((r,i)=>{const t=exact.thresholdBest[i],observed=audited.find(t=>t.id===r.ticketId);return r.proven&&(Boolean(t)!==Boolean(r.ticketId)||t&&(!observed||Math.abs(t.probability-observed.probability)>1e-10||Math.abs(t.returned-observed.returned)>1e-6))?[i]:[];});}
 return out;
}
