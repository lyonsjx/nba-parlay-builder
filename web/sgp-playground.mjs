// Sandbox orchestration only. All probability, funding and compatibility math is reused.
import {validateSlip,analyzeSlip} from './betslip-advisor.mjs';
import {contractKey,playerStatKey,ticketIdentity} from './candidate-pool.mjs';
import {priceAvailable,priceStatus,legDecimal} from './points-math.mjs';
import {fundedTicketGoal} from './ticket-funding.mjs';
import {quoteSnapshot,checkExactQuote,priceSignature,financialTerms} from './sgp-pricing.mjs';
export const PLAYGROUND_KEY='courtside-sgp-playground-v1',VERSION='sgp-playground-v1';
const clone=x=>structuredClone(x);
export function scenario({gameId,book,legs=[],settings={},name='Untitled scenario'}={}){
 if(!/^\d{10}$/.test(String(gameId))||!['fanduel','bet365'].includes(book))throw Error('Select one matchup and sportsbook.');
 const s={version:VERSION,gameId,book,name:String(name).slice(0,80),legs:clone(legs),locks:[],quote:null,quoteHistory:[],settings:{stake:25,boost:0,returnGoal:200,funding:'cash',bonusStakeReturned:false,minHit:70,...settings},updatedAt:new Date().toISOString()};
 validateScenario(s);return s;
}
export function validateScenario(s){
 if(s?.version!==VERSION||!/^\d{10}$/.test(String(s.gameId))||!['fanduel','bet365'].includes(s.book)||!Array.isArray(s.legs)||s.legs.length>8)throw Error('Invalid sandbox scenario.');
 if(s.legs.length){validateSlip(s.legs);if(s.legs.some(l=>l.book!==s.book||l.gameId!==s.gameId)||new Set(s.legs.map(playerStatKey)).size!==s.legs.length)throw Error('Keep one target per player/stat, in one game and book.');}
 if(typeof s.name!=='string'||s.name.length>80||!Array.isArray(s.quoteHistory)||s.quoteHistory.length>10||s.quoteHistory.some(q=>!q||typeof q!=='object')||s.quote!==null&&(!s.quote||typeof s.quote!=='object'))throw Error('Invalid saved scenario metadata.');
 if(!Array.isArray(s.locks)||s.locks.some(k=>!s.legs.some(l=>contractKey(l)===k))||new Set(s.locks).size!==s.locks.length)throw Error('Invalid sandbox locks.');
 fundedTicketGoal({...s.settings,legGoal:s.legs.length||6});
 if(!Number.isFinite(s.settings.minHit)||s.settings.minHit<0||s.settings.minHit>100)throw Error('Replacement hit floor must be 0–100%.');
 return s;
}
function invalidateQuote(s,reason){if(s.quote){s.quoteHistory=[...(s.quoteHistory||[]),{...s.quote,invalidatedAt:new Date().toISOString(),reason}].slice(-10);s.quote=null;}}
export function editScenario(original,action){
 validateScenario(original);const s=clone(original),old=ticketIdentity(s.legs),terms=JSON.stringify(financialTerms(s.settings)),prices=priceSignature(s.legs);
 const index=action.index,leg=s.legs[index];
 if(['replace','remove'].includes(action.type)&&(!leg||s.locks.includes(contractKey(leg))))throw Error('Unlock this leg before changing it.');
 if(action.type==='add'){if(s.legs.length>=8)throw Error('A scenario supports up to eight legs.');s.legs.push(clone(action.leg));}
 else if(action.type==='replace')s.legs[index]=clone(action.leg);
 else if(action.type==='remove')s.legs.splice(index,1);
 else if(action.type==='lock'){if(!leg)throw Error('Selection missing.');const k=contractKey(leg);s.locks=s.locks.includes(k)?s.locks.filter(x=>x!==k):[...s.locks,k];}
 else if(action.type==='settings')s.settings={...s.settings,...action.settings};
 else if(action.type==='ticket'){if(s.locks.some(k=>!action.legs.some(l=>contractKey(l)===k)))throw Error('The proposed ticket changes a locked leg.');s.legs=clone(action.legs);}
 else throw Error('Unknown sandbox change.');
 if(old!==ticketIdentity(s.legs)||terms!==JSON.stringify(financialTerms(s.settings))||prices!==priceSignature(s.legs))invalidateQuote(s,'Selections, individual prices or financial terms changed');
 s.updatedAt=new Date().toISOString();return validateScenario(s);
}
export function refreshScenario(original,pool,{now=Date.now()}={}){
 validateScenario(original);if(pool.book!==original.book||pool.gameId!==original.gameId)throw Error('Cache response belongs to another game/book.');
 const s=clone(original),byKey=new Map(pool.rows.map(l=>[contractKey(l),l]));
 s.legs=s.legs.map(l=>byKey.has(contractKey(l))?clone(byKey.get(contractKey(l))):{...l,priceStale:true,offerUnavailable:true,recommendation:{status:'unavailable',estimatedHit:null}});
 if(s.quote&&!checkExactQuote(s.quote,s.legs,s.settings,{now}).valid)invalidateQuote(s,'Quote or relevant market observation changed or aged');
 return s;
}
export function evaluateScenario(s,pool,{now=Date.now()}={}){
 validateScenario(s);if(!s.legs.length)return {legCount:0,probability:null,hypotheticalReturn:null,hypotheticalNet:null,actualPricing:{valid:false,reason:'Empty scenario'},compatibility:{status:'unknown',flags:[]},assessment:[],targetMet:false,weakest:null};
 const r=analyzeSlip({slip:{legs:s.legs,quoteMeta:s.quote,quoteNeedsCheck:!s.quote},settings:{...s.settings,legCount:s.legs.length},candidates:pool.rows,coverage:pool.coverage,evidence:pool.evidence,readOnly:true,now});
 const weakestMilestone=r.original.weakest===null?null:r.assessment.reduce((a,b)=>!a||b.probability<a.probability?b:a,null)?.leg;
 return {...r.original,weakestMilestone,assessment:r.assessment,hypotheticalNet:r.original.hypotheticalReturn===null?null:r.original.hypotheticalReturn-(s.settings.funding==='bonus'?0:Number(s.settings.stake)),priceCurrent:s.legs.every(l=>priceAvailable(l,now)),priceStates:s.legs.map(l=>priceStatus(l,now)),warnings:r.warnings};
}
export function enterQuote(original,american,{accepted=false,now=Date.now()}={}){
 if(!accepted)throw Error('Confirm this book accepted every exact selection at this quote.');
 validateScenario(original);if(!original.legs.length||original.legs.some(l=>!priceAvailable(l,now)))throw Error('Current offered prices are needed before recording a comparable exact quote.');
 const s=clone(original);invalidateQuote(s,'Replaced by a new manual quote');s.quote=quoteSnapshot(s.legs,Number(american),s.settings,{observedAt:new Date(now).toISOString()});return s;
}
export function copyPayload(s,pool,scope,{now=Date.now()}={}){
 validateScenario(s);if(scope.book!==s.book||scope.game!==s.gameId)throw Error('Select this scenario’s game and sportsbook in Builder before copying.');
 if(!s.legs.length)throw Error('Add at least one milestone.');
 const current=refreshScenario(s,pool,{now});
 for(let i=0;i<s.legs.length;i++){
  const a=s.legs[i],b=current.legs[i];
  if(!priceAvailable(b,now)||b.gameStatus!==1||Date.parse(b.startsAt)<=now)throw Error('A contract is stale, withdrawn or past tipoff. Your slip is unchanged.');
  if(legDecimal(a)!==legDecimal(b)||a.id!==b.id)throw Error('Individual prices changed. Review the updated scenario.');
 }
 const evaluated=evaluateScenario(current,pool,{now});if(evaluated.compatibility.blocked||evaluated.compatibility.conflictingObservations)throw Error('Compatibility is blocked or conflicting.');
 return {book:s.book,gameId:s.gameId,legs:clone(current.legs)};
}
export function saveScenarios(storage,list,draft){
 if(!Array.isArray(list)||list.length>12)throw Error('Save up to twelve scenarios.');
 list.forEach(validateScenario);if(draft)validateScenario(draft);
 const raw=JSON.stringify({version:VERSION,scenarios:list,draft});if(raw.length>1500000)throw Error('Saved scenarios exceed the local storage limit.');
 storage.setItem(PLAYGROUND_KEY,raw);
}
export function loadScenarios(storage){
 const raw=storage.getItem(PLAYGROUND_KEY);if(!raw)return {scenarios:[],draft:null};
 if(raw.length>1500000)throw Error('Saved scenario data is too large. Original storage was preserved.');
 const v=JSON.parse(raw);if(v.version!==VERSION||!Array.isArray(v.scenarios)||v.scenarios.length>12)throw Error('Saved scenario data could not be verified.');
 v.scenarios.forEach(validateScenario);if(v.draft)validateScenario(v.draft);return clone(v);
}
