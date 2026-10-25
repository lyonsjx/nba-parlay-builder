// Offline counterfactual strategy definitions. Not imported by production.
import {optimizeFrontier} from './web/lab-frontier.mjs';
import {contractKey,ticketIdentity} from './web/candidate-pool.mjs';
import {legDecimal} from './web/points-math.mjs';
import {evaluateCompatibility} from './web/sgp-compatibility.mjs';
import {validateInput} from './replay_policies.mjs';

export const STRATEGIES=Object.freeze([
 {id:'flex-balanced',description:'Flexible 3–8; current Balanced choice; $200 soft target'},
 {id:'fixed-six',minLegs:6,maxLegs:6,description:'Exactly six legs; same $200 Balanced preferences'},
 {id:'higher-probability',objective:'probability',minimumReturn:100,description:'Highest independent hit estimate on the sampled frontier paying at least $100'},
 {id:'higher-payout',objective:'payout',minimumReturn:300,minimumProbability:.10,description:'Highest independent hit estimate on the sampled frontier paying at least $300, with at least 10% ticket probability'},
 {id:'floor-70',hardMinHit:70,description:'Balanced, with an explicit 70% individual probability floor'},
 {id:'floor-80',hardMinHit:80,description:'Balanced, with an explicit 80% individual probability floor'},
 {id:'floor-90',hardMinHit:90,description:'Balanced, with an explicit 90% individual probability floor'},
 {id:'target-100',returnGoal:100,description:'Balanced, with a $100 soft preferred return'},
 {id:'target-400',returnGoal:400,description:'Balanced, with a $400 soft preferred return'}
]);
export const WORK_CHECKS=4096;
export function chooseTicket(result,profile){
 if(!profile.objective)return result.primary;
 return [result.primary,...result.alternatives].filter(t=>t&&t.returned>=profile.minimumReturn-1e-8&&t.probability>=(profile.minimumProbability||0))
  .sort((a,b)=>b.probability-a.probability||a.returned-b.returned||a.id.localeCompare(b.id))[0]||null;
}
export function simulateCase(c,{workChecks=WORK_CHECKS}={}){
 const now=validateInput(c),cache=new Map(),records=[];
 if(!Number.isInteger(workChecks)||workChecks<2||workChecks>16384)throw Error('Invalid deterministic work budget');
 for(const profile of STRATEGIES){
  const settings={book:c.book,gameId:c.gameId,stake:25,returnGoal:200,boost:0,funding:'cash',bonusStakeReturned:false,minLegs:3,maxLegs:8,preferredHit:80,targetStrength:.75,hardMinHit:null,maxRuntimeMs:2500,now,evidence:[],...Object.fromEntries(['minLegs','maxLegs','hardMinHit','returnGoal'].filter(k=>profile[k]!==undefined).map(k=>[k,profile[k]]))};
  const key=JSON.stringify(settings);let result=cache.get(key),checks=0;const start=performance.now();
  const reused=Boolean(result);
  if(!result){result=optimizeFrontier(c.rows,{...settings,clock:()=>++checks>=workChecks?2501:0});cache.set(key,result);}
  const t=chooseTicket(result,profile);
  if(t){
   if(t.legs.some(l=>l.book!==c.book||l.gameId!==c.gameId)||new Set(t.legs.map(l=>l.gameId)).size!==1)throw Error('Mixed scope output');
   if(t.legs.some(l=>!c.rows.some(r=>contractKey(r)===contractKey(l)&&legDecimal(r)===legDecimal(l))))throw Error('Contract not in original snapshot');
   if(evaluateCompatibility(t.legs,{book:c.book,now,evidence:[]}).blocked)throw Error('Incompatible ticket');
  }
  const selected=t?t.legs.map(l=>Object.fromEntries(['id','book','gameId','playerId','name','metric','threshold','american','decimal','startsAt','checkedAt','team'].map(k=>[k,l[k]]))):[];
  records.push({caseId:c.id,inputHash:c.inputHash,policyId:profile.id,slate:c.slate,book:c.book,gameId:c.gameId,informationCutoff:c.informationCutoff,selected,selectionIdentity:t?ticketIdentity(t.legs):null,estimatedProbability:t?t.legs.reduce((p,l)=>p*l.recommendation.estimatedHit/100,1):null,hypotheticalPayout:t?.returned??null,legCount:selected.length,stake:25,boost:0,funding:'cash',returnGoal:settings.returnGoal,status:t?'selected':'no-qualifying-ticket',solverStatus:result.status,thresholdSearchProven:result.search.proven,balancedProvenOptimal:false,frontierComplete:false,search:{...result.search,deterministicWorkChecks:workChecks},sharedSearchReused:reused,elapsedMs:performance.now()-start,diagnostics:result.diagnostics,compatibility:t?.compatibility??null,actualQuote:null,completeTicketOutcome:null,legsHit:null,outcomeStatus:'not-evaluated',originalFidelity:'Counterfactual fixed policy on archived pregame inputs, not an attested original recommendation',probabilityBasis:'Product of archived Bayesian marginal means under independence',payoutBasis:'Hypothetical multiplied individual prices; no executable SGP-price claim'});
 }
 return records;
}
