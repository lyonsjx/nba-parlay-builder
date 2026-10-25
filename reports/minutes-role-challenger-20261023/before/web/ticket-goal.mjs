import {legDecimal,parlayPrice,applyProfitBoost} from './points-math.mjs';

export const DEFAULT_TICKET_GOAL={stake:25,returnGoal:200,legGoal:6};
export function ticketGoal({stake=25,returnGoal=200,legGoal=6,boost=0,legs=[],quoted=''}={}){
 stake=Number(stake);returnGoal=Number(returnGoal);legGoal=Number(legGoal);boost=Number(boost);
 if(!Number.isFinite(stake)||stake<=0||!Number.isFinite(returnGoal)||returnGoal<=stake)throw new Error('Set a return goal greater than your stake.');
 if(!Number.isInteger(legGoal)||legGoal<1||legGoal>8)throw new Error('Choose a target of one to eight legs.');
 applyProfitBoost(2,boost); // Share the ticket's boost validation.
 const requiredDecimal=1+(returnGoal/stake-1)/(1+boost/100);
 const product=legs.reduce((value,leg)=>value*legDecimal(leg),1);
 const remainingSlots=Math.max(0,legGoal-legs.length);
 const payoutPace=remainingSlots?Math.max(1,requiredDecimal/product)**(1/remainingSlots):requiredDecimal**(1/legGoal);
 const fullPrice=legs.length?parlayPrice(legs,quoted):null;
 const estimatedReturn=fullPrice?stake*applyProfitBoost(fullPrice.decimal,boost):null;
 return {stake,returnGoal,legGoal,boost,requiredDecimal,remainingSlots,payoutPace,estimatedReturn,
  returnMet:estimatedReturn!==null&&estimatedReturn+1e-8>=returnGoal,quoteUsed:fullPrice?.source==='quote'};
}
