import {availabilityBlocked} from './pregame-intelligence.mjs';
// Interactive preference search only. No estimator, feed or frozen cohort imports.
import {contractKey,playerStatKey,ticketIdentity,deduplicateContracts} from './candidate-pool.mjs';
import {legDecimal,priceAvailable,isInPlay,americanOdds} from './points-math.mjs';
import {compileCompatibility,evaluateCompatibility,COMPATIBILITY_POLICY} from './sgp-compatibility.mjs';
import {interactiveEvidence} from './interactive-evidence.mjs';
import {cashWinnings} from './ticket-funding.mjs';
export const AUTO_VERSION='soft-target-supported-bounds-v1';
export const AUTO_DEFAULTS=Object.freeze({stake:25,returnGoal:200,preferredHit:80,minLegs:3,maxLegs:8,hardMinHit:null,targetStrength:.75,maxRuntimeMs:1000,boost:0,funding:'cash',bonusStakeReturned:false,lockedLegs:[]});
const cmp=(a,b)=>a<b?-1:a>b?1:0,EPS=1e-11;
export function strategy(input={}){
 const c={...AUTO_DEFAULTS,...input};
 if(!['fanduel','bet365'].includes(c.book))throw Error('Choose one sportsbook');
 for(const [k,lo,hi] of [['stake',.01,10000],['returnGoal',.01,1e7],['preferredHit',1,100],['targetStrength',0,2],['maxRuntimeMs',1,30000],['boost',0,10000]])if(!Number.isFinite(c[k])||c[k]<lo||c[k]>hi)throw Error('Invalid '+k);
 if(c.hardMinHit!==null&&(!Number.isFinite(c.hardMinHit)||c.hardMinHit<0||c.hardMinHit>100))throw Error('Invalid explicit probability floor');
 if(!Number.isInteger(c.minLegs)||!Number.isInteger(c.maxLegs)||c.minLegs<3||c.maxLegs>8||c.minLegs>c.maxLegs)throw Error('Choose 3–8 legs');
 if(!['cash','bonus'].includes(c.funding)||typeof c.bonusStakeReturned!=='boolean')throw Error('Invalid funding');
 if(!Array.isArray(c.lockedLegs)||c.lockedLegs.length>c.maxLegs)throw Error('Too many locked selections');
 if(c.boost&&!c.promotionVerified)throw Error('A configured promotion must be verified before applying a boost');
 if(c.promotion){const p=c.promotion;if(p.book!==c.book||p.status!=='available'||!p.confirmed||c.funding!=='cash'||c.stake>p.maxStake)throw Error('Promotion unavailable or ineligible');c.minLegs=Math.max(c.minLegs,p.minLegs);c.maxLegs=Math.min(c.maxLegs,p.maxLegs);if(c.minLegs>c.maxLegs)throw Error('No eligible promotion leg count');}
 return c;
}
export function preferenceTerms(c){
 const returned=c.funding==='cash'||c.bonusStakeReturned;
 const required=Math.max(1+Math.max(0,c.returnGoal-(returned?c.stake:0))/(c.stake*(1+c.boost/100)),c.promotion?.bonusCap==null?1:(c.returnGoal-c.promotion.bonusCap)/c.stake);
 return {targetDecimal:required,logTarget:Math.log(required),a:c.targetStrength,b:.1*c.targetStrength};
}
export function preference(logP,belowPreference,logD,c){const t=preferenceTerms(c);return logP+belowPreference+t.a*Math.min(logD,t.logTarget)+t.b*Math.max(0,logD-t.logTarget);}
export function prepare(rows,input){
 const c=strategy(input),now=c.now??Date.now(),removed={invalid:0,staleOrStarted:0,unavailableModel:0,explicitFloor:0,wrongGame:0};
 const eligible=[];
 for(const r of deduplicateContracts(rows)){
  try{if(r.book!==c.book||!/^\d{10}$/.test(String(r.gameId))||!/^\d+$/.test(String(r.playerId||''))||!r.id||!Number.isFinite(Date.parse(r.startsAt))||legDecimal(r)<=1)throw Error();}catch{removed.invalid++;continue;}
  if(c.gameId&&r.gameId!==c.gameId){removed.wrongGame++;continue;}
  if(c.promotion&&!c.promotion.markets.includes(r.metric)){removed.invalid++;continue;}
  if(r.gameStatus!==1||isInPlay(r,now)||!priceAvailable(r,now)){removed.staleOrStarted++;continue;}
  if(availabilityBlocked(r,now)){removed.confirmedUnavailable=(removed.confirmedUnavailable||0)+1;continue;}
  const m=r.recommendation;
  if(m?.status!=='ready'||m.eligible!==true||!Number.isFinite(m.estimatedHit)||m.estimatedHit<0||m.estimatedHit>100){removed.unavailableModel++;continue;}
  if(c.hardMinHit!==null&&m.estimatedHit<c.hardMinHit){removed.explicitFloor++;continue;}
  const p=m.estimatedHit/100,lp=Math.log(p),penalty=Math.log(Math.min(1,p/(c.preferredHit/100)));
  eligible.push({row:r,key:contractKey(r),group:playerStatKey(r),lp,penalty,lq:lp+penalty,ld:Math.log(legDecimal(r)),quality:Number(interactiveEvidence(r).effectiveGames)||0});
 }
 if(new Set(eligible.map(e=>e.row.gameId)).size>1)throw Error('Optimize each game separately');
 const byKey=new Map(eligible.map(e=>[e.key,e]));const locked=c.lockedLegs.map(l=>byKey.get(contractKey(l)));
 if(locked.some(l=>!l)||new Set(locked.map(l=>l.group)).size!==locked.length)throw Error('Locked selections are unavailable, stale, or conflicting');
 const compat=compileCompatibility(eligible.map(e=>e.row),{book:c.book,evidence:c.evidence||[],now});
 if(compat.blocked(locked.map(l=>l.row),false))throw Error('Locked selections are incompatible');
 const lockedGroups=new Set(locked.map(l=>l.group)),map=new Map();
 for(const e of eligible)if(!lockedGroups.has(e.group)){if(!map.has(e.group))map.set(e.group,[]);map.get(e.group).push(e);}
 const t=preferenceTerms(c),potential=e=>e.lq+t.a*e.ld;
 const groups=[...map.values()];for(const g of groups)g.sort((a,b)=>potential(b)-potential(a)||cmp(a.key,b.key));
 groups.sort((a,b)=>potential(b[0])-potential(a[0])||cmp(a[0].group,b[0].group));
 return {c,now,removed,eligible,locked,groups,compat,terms:t};
}
function dp(groups,K,weight){const n=groups.length,d=Array.from({length:n+1},()=>Array(K+1).fill(-Infinity));d[n][0]=0;for(let i=n-1;i>=0;i--){d[i][0]=0;const w=Math.max(...groups[i].map(weight));for(let k=1;k<=K;k++)d[i][k]=Math.max(d[i+1][k],w+d[i+1][k-1]);}return d;}
function summaries(selected,c,now){
 const legs=selected.map(e=>e.row).sort((a,b)=>cmp(contractKey(a),contractKey(b))),lp=selected.reduce((s,e)=>s+e.lp,0),penalty=selected.reduce((s,e)=>s+e.penalty,0),ld=selected.reduce((s,e)=>s+e.ld,0),decimal=Math.exp(ld),returned=c.promotion?c.stake*decimal+Math.min(c.stake*(decimal-1)*c.boost/100,c.promotion.bonusCap??Infinity):cashWinnings(decimal,c),logScore=preference(lp,penalty,ld,c);
 return {id:ticketIdentity(legs),legs,legCount:legs.length,meanProbability:Math.exp(lp),probability:Math.exp(lp),logScore,score:Math.exp(logScore),decimal,american:americanOdds(decimal),returned,hypotheticalReturn:returned,targetMet:returned+1e-8>=c.returnGoal,targetDifference:returned-c.returnGoal,evidenceQuality:selected.reduce((s,e)=>s+e.quality,0),unverifiedConcerns:legs.reduce((s,l,i)=>s+legs.slice(i+1).filter(r=>r.playerId===l.playerId).length,0),compatibility:evaluateCompatibility(legs,{book:c.book,evidence:c.evidence||[],now}),pricing:'hypothetical-multiplied',model:'independence',funding:c.funding};
}
function better(a,b,prob=false){if(!b)return true;const x=prob?a.probability:a.logScore,y=prob?b.probability:b.logScore;if(x>y+EPS)return true;if(x<y-EPS)return false;if(a.evidenceQuality!==b.evidenceQuality)return a.evidenceQuality>b.evidenceQuality;if(a.unverifiedConcerns!==b.unverifiedConcerns)return a.unverifiedConcerns<b.unverifiedConcerns;if(Math.abs(a.returned-b.returned)>1e-8)return a.returned<b.returned;return cmp(a.id,b.id)<0;}
// A: the existing suffix probability/price bound adapted to soft preferences.
// C: supporting hyperplanes of the two-dimensional probability/price frontier.
// Both share one traversal across leg counts. Only test code uses exhaustive.
export function optimizeAutomatic(rows,input={},algorithm='supported'){
 const started=performance.now(),P=prepare(rows,input),{c,now,locked,groups,compat,terms}=P;
 const clock=c.clock||(()=>performance.now()),begin=clock(),budget=c.maxRuntimeMs,N=groups.length,K=c.maxLegs-locked.length;
 const probs=dp(groups,K,e=>e.lp),qs=dp(groups,K,e=>e.lq),odds=dp(groups,K,e=>e.ld);
 const lambdas=algorithm==='supported'?[0,.25,.5,.75,1]:[];
 const supports=lambdas.map(l=>dp(groups,K,e=>e.lq+(l*terms.a+(1-l)*terms.b)*e.ld));
 const duals=algorithm==='supported'?[0,.25,.5,1,2,4]:[],targetBounds=duals.map(mu=>dp(groups,K,e=>e.lq+(terms.b+mu)*e.ld));
 const byCount={},bestTarget={ticket:null},highest={ticket:null};let primary=null,nodes=0,pruned=0,feasible=0,timedOut=false;
 const selected=[...locked],chosen=locked.map(e=>e.row),lockedLP=locked.reduce((s,e)=>s+e.lp,0),lockedQ=locked.reduce((s,e)=>s+e.lq,0),lockedD=locked.reduce((s,e)=>s+e.ld,0);
 function bound(i,k,q,d){if(!Number.isFinite(qs[i]?.[k]))return -Infinity;if(!lambdas.length)return preference(q+qs[i][k],0,d+odds[i][k],c);return Math.min(...lambdas.map((l,j)=>q+(l*terms.a+(1-l)*terms.b)*d+(1-l)*(terms.a-terms.b)*terms.logTarget+supports[j][i][k]));}
 const rootUpper=Math.max(...Array.from({length:c.maxLegs-c.minLegs+1},(_,j)=>bound(0,c.minLegs+j-locked.length,lockedQ,lockedD)));
 function consider(lp,q,d){if(c.promotion&&(Math.exp(d)+1e-10<c.promotion.minOdds||c.promotion.maxOdds!=null&&Math.exp(d)>c.promotion.maxOdds+1e-10)||compat.blocked(chosen,true))return;feasible++;
  const score=preference(q,0,d,c),prob=Math.exp(lp),count=selected.length,target=d+1e-10>=terms.logTarget;
  if(primary&&score<primary.logScore-EPS&&byCount[count]&&score<byCount[count].logScore-EPS&&highest.ticket&&prob<highest.ticket.probability-EPS&&(!target||bestTarget.ticket&&score<bestTarget.ticket.logScore-EPS))return;
  const t=summaries(selected,c,now);if(better(t,primary))primary=t;if(better(t,byCount[t.legCount]))byCount[t.legCount]=t;if(t.targetMet&&better(t,bestTarget.ticket))bestTarget.ticket=t;if(better(t,highest.ticket,true))highest.ticket=t;
 }
 // Feasible seeds from support-function suffix optima, reused for every size.
 if(algorithm!=='exhaustive')for(const l of [...lambdas,1.01]){
  const weight=e=>l===1.01?e.lp:e.lq+(l*terms.a+(1-l)*terms.b)*e.ld;
  const table=l===1.01?probs:supports[lambdas.indexOf(l)];if(!table)continue;
  for(let size=Math.max(c.minLegs,locked.length);size<=c.maxLegs;size++){
   let k=size-locked.length;if(k>N)continue;
   for(let i=0;i<N&&k;i++){const e=groups[i].reduce((a,b)=>weight(a)>=weight(b)?a:b);if(weight(e)+table[i+1][k-1]>=table[i+1][k]-EPS){selected.push(e);chosen.push(e.row);k--;}}
   if(!k&&!compat.blocked(chosen,false))consider(selected.reduce((s,e)=>s+e.lp,0),selected.reduce((s,e)=>s+e.lq,0),selected.reduce((s,e)=>s+e.ld,0));selected.length=locked.length;chosen.length=locked.length;
  }
 }
 function visit(i,lp,q,d){
  if((nodes++&63)===0&&clock()-begin>=budget){timedOut=true;return;}
  const count=selected.length;
  if(count>=c.minLegs)consider(lp,q,d);
  if(count>=c.maxLegs||i>=N)return;
  if(algorithm!=='exhaustive'){
   let useful=false;
   for(let countGoal=Math.max(count+1,c.minLegs);countGoal<=c.maxLegs;countGoal++){
    const k=countGoal-count;if(k>N-i)continue;const upper=bound(i,k,q,d),pUpper=Math.exp(lp+probs[i][k]);
    const targetUpper=duals.length?Math.min(...duals.map((mu,j)=>q+(terms.b+mu)*d+(terms.a-terms.b-mu)*terms.logTarget+targetBounds[j][i][k])):upper;
    if(!byCount[countGoal]||upper>=byCount[countGoal].logScore-EPS||!highest.ticket||pUpper>=highest.ticket.probability-EPS||Math.exp(d+odds[i][k])+1e-10>=terms.targetDecimal&&(!bestTarget.ticket||targetUpper>=bestTarget.ticket.logScore-EPS)){useful=true;break;}
   }
   if(!useful){pruned++;return;}
  }
  for(let j=i;j<N&&!timedOut;j++){
   if(count+N-j<c.minLegs)break;
   for(const e of groups[j]){
    selected.push(e);chosen.push(e.row);
    if(!compat.blocked(chosen,false))visit(j+1,lp+e.lp,q+e.lq,d+e.ld);else pruned++;
    selected.pop();chosen.pop();if(timedOut)break;
   }
  }
 }
 visit(0,lockedLP,lockedQ,lockedD);
 const proven=!timedOut,status=timedOut?'timed-out':primary?'proven-optimal':'no-valid-ticket';
 return {version:AUTO_VERSION,compatibilityPolicy:COMPATIBILITY_POLICY,algorithm,status,primary,alternatives:[bestTarget.ticket,highest.ticket,...Object.values(byCount)].filter((t,i,a)=>t&&t.id!==primary?.id&&a.findIndex(x=>x?.id===t.id)===i),byLegCount:byCount,bestTarget:bestTarget.ticket,highestProbability:highest.ticket,diagnostics:{received:rows.length,eligible:P.eligible.length,groups:N+locked.length,removed:P.removed,softFilters:'No default hard probability, odds, edge, or sample-size floor'},search:{proven,scope:'received valid market pool; sportsbook coverage may be incomplete',nodes,pruned,observedFeasibleTickets:feasible,totalFeasibleTickets:null,elapsedMs:performance.now()-started,timedOut,upperLogScore:proven?primary?.logScore??null:rootUpper,relativeGap:proven?0:primary&&Number.isFinite(rootUpper)?Math.max(0,Math.expm1(rootUpper-primary.logScore)):null},settings:{...c,clock:undefined,evidence:undefined,now:undefined},assumptions:'Preference score, not validated profitability. Independent marginal probabilities; multiplied prices are hypothetical, not executable SGP quotes.'};
}

// A benchmark-only, identical-cohort binary integer formulation export.
export function integerProblem(rows,c){const p=prepare(rows,c),{a,b,logTarget}=p.terms;const conflicts=[];for(let i=0;i<p.eligible.length;i++)for(let j=i+1;j<p.eligible.length;j++)if(p.compat.blocked([p.eligible[i].row,p.eligible[j].row],false))conflicts.push([i,j]);return {c:p.c,version:AUTO_VERSION,rows:p.eligible.map(e=>({key:e.key,group:e.group,lp:e.lp,lq:e.lq,ld:e.ld,A:e.lq+a*e.ld,B:e.lq+b*e.ld,row:e.row})),constant:(a-b)*logTarget,locks:p.locked.map(e=>e.key),conflicts,evidence:c.evidence||[]};}
