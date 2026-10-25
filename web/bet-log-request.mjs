// Send journal contracts and quote provenance, never copied market analyses.
const pick=(value,fields)=>Object.fromEntries(fields.filter(k=>Object.hasOwn(value,k)).map(k=>[k,value[k]]));
export function betLogRequest(draft){
 const request={...draft,legs:draft.legs.map(leg=>pick(leg,['id','gameId','playerId','name','gameLabel','startsAt','metric','threshold','american','decimal','book','checkedAt','updatedAt']))};
 if(draft.quoteObservation){
  const q=draft.quoteObservation;
  request.quoteObservation=pick(q,['ticketId','book','american','observedAt','sourceType','allLegsAccepted','needsCheck']);
  if(q.terms)request.quoteObservation.terms=pick(q.terms,['stake','boost','funding','bonusStakeReturned']);
 }
 return request;
}
