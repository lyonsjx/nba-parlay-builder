export function decimalOdds(american){const n=Number(american);if(!Number.isFinite(n)||!Number.isInteger(n)||Math.abs(n)<100)throw new Error('Enter American odds of +100 or higher, or -100 or lower.');return n>0?1+n/100:1+100/Math.abs(n);}
export function americanOdds(decimal){return decimal>=2?(decimal-1)*100:-100/(decimal-1);}
export function formatAmerican(value){return (value>=0?'+':'')+Math.round(value).toLocaleString('en-CA');}
export function legDecimal(leg){
 const fallback=decimalOdds(leg.american);
 if(leg.book!=='bet365'||leg.decimal==null)return fallback;
 const value=leg.decimal;
 if(!Number.isFinite(value)||value<1.00001||value>100001||Math.abs(americanOdds(value)-Number(leg.american))>.500001)throw new Error('Decimal odds do not match the displayed American price.');
 return value;
}
export function replacePlayerLeg(legs,leg){return [...legs.filter(old=>!((old.book||'fanduel')===(leg.book||'fanduel')&&old.gameId===leg.gameId&&(old.metric||'PTS')===(leg.metric||'PTS')&&(old.playerId&&leg.playerId?old.playerId===leg.playerId:old.name===leg.name))),leg];}
export function restoreLegs(stored,categories,book='fanduel'){
 if(!Array.isArray(stored))return [];
 return stored.flatMap(leg=>{
  const metric=leg?.metric||'PTS';
  const category=categories.find(c=>c.metric===metric);
  if(!leg||leg.book!==book||!['fanduel','bet365'].includes(book)||!leg.id||!leg.gameId||!category||!Number.isInteger(leg.threshold)||leg.threshold<=0)return [];
  if(category.targets?!category.targets.includes(leg.threshold):leg.threshold%(category.step||1)!==0)return [];
  try{legDecimal(leg);}catch{return [];}
  return [{...leg,metric,id:(book==='bet365'?'bet365:':'')+[leg.gameId,leg.playerId||leg.id.replace(/^bet365:/,'').split(':')[1],metric,leg.threshold].join(':')}];
 }).reduce((legs,leg)=>replacePlayerLeg(legs,leg),[]).slice(0,8);
}
export function parlayPrice(legs,quoted=''){
 if(!legs.length)return {decimal:null,source:'empty'};
 if(new Set(legs.map(leg=>leg.book||'fanduel')).size>1)throw new Error('Keep each ticket with one sportsbook.');
 if(quoted.trim())return {decimal:decimalOdds(Number(quoted)),source:'quote'};
 const sameGame=new Set(legs.map(leg=>leg.gameId)).size<legs.length;
 return {decimal:legs.reduce((p,leg)=>p*legDecimal(leg),1),source:sameGame?'estimate':'independent'};
}
export function applyProfitBoost(decimal,percent=''){
 const boost=Number(percent);
 if(!Number.isFinite(boost)||boost<0||boost>10000)throw new Error('Enter a profit boost between 0% and 10,000%.');
 if(!Number.isFinite(decimal)||decimal<=1)throw new Error('A valid ticket price is needed to apply a boost.');
 return 1+(decimal-1)*(1+boost/100);
}
export function priceTimestamp(leg){return Date.parse(leg.checkedAt||leg.updatedAt);}
export function isInPlay(leg,now=Date.now()){return leg.gameStatus===2||(Number.isFinite(Date.parse(leg.startsAt))&&Date.parse(leg.startsAt)<=now);}
export function pricePhase(leg,now=Date.now()){
 if(leg.gameStatus===3)return 'final';
 if(!isInPlay(leg,now))return 'pregame';
 const updated=Date.parse(leg.book==='bet365'||leg.sourceProvider==='fanlinewire'?leg.checkedAt:leg.updatedAt),starts=Date.parse(leg.startsAt);
 return Number.isFinite(updated)&&updated>=Math.min(starts,now)&&updated<=now+120000?'live':'saved';
}
export function priceStatus(leg,now=Date.now()){
 const starts=Date.parse(leg.startsAt),stamp=priceTimestamp(leg);
 if(leg.gameStatus===3)return 'final';
 if(leg.offerUnavailable||!Number.isFinite(starts))return 'unavailable';
 if(isInPlay(leg,now)&&pricePhase(leg,now)==='saved')return 'saved';
 return !leg.priceStale&&Number.isFinite(stamp)&&now-stamp<=(isInPlay(leg,now)?120000:900000)&&now-stamp>=-120000?'current':'stale';
}
export function priceAvailable(leg,now=Date.now()){return priceStatus(leg,now)==='current';}
export function priceSelectable(leg){try{legDecimal(leg);return true;}catch{return false;}}
export function priceRefreshDue(leg,lastAttempt=0,now=Date.now()){
 const interval=isInPlay(leg,now)?60000:600000,backoff=isInPlay(leg,now)?60000:300000;
 return leg.gameStatus!==3&&(!leg.checkedAt||!Number.isFinite(priceTimestamp(leg))||now-priceTimestamp(leg)>=interval)&&now-lastAttempt>=backoff;
}
export function reconcileLegPrices(legs,rows,context){
 const book=context.book||'fanduel';
 const matching=new Map(rows.filter(row=>row.gameId===context.gameId&&(row.metric||'PTS')===context.metric&&row.book===book).map(row=>[row.id,row]));
 let changed=false,oddsChanged=false;
 const next=legs.map(leg=>{
  if((leg.book||'fanduel')!==book||leg.gameId!==context.gameId||(leg.metric||'PTS')!==context.metric)return leg;
  const row=matching.get(leg.id),previous=priceTimestamp(leg);
  const stamp=row?priceTimestamp(row):Date.parse(context.checkedAt);
  if(!Number.isFinite(stamp)||(Number.isFinite(previous)&&stamp<previous))return leg;
  let updated;
  if(row){
   let decimal;try{decimal=legDecimal(row);}catch{return leg;}
   updated={...leg,american:row.american,decimal,breakEven:100/decimal,updatedAt:row.updatedAt,checkedAt:row.checkedAt||row.updatedAt,startsAt:row.startsAt||leg.startsAt,priceStale:!!row.priceStale,offerUnavailable:!!row.offerUnavailable,...(row.sourceProvider?{sourceProvider:row.sourceProvider}:{})};
   if(row.gameStatus!=null)updated.gameStatus=row.gameStatus;
   if(Number(leg.american)!==Number(row.american)||Math.abs(legDecimal(leg)-decimal)>1e-12)oddsChanged=true;
  }else if(context.complete){
   updated={...leg,offerUnavailable:true,checkedAt:context.checkedAt};
  }else return leg;
  if(JSON.stringify(updated)!==JSON.stringify(leg)){changed=true;return updated;}
  return leg;
 });
 return {legs:next,changed,oddsChanged};
}
