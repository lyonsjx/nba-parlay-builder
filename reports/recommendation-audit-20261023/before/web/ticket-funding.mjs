// Interactive funding rules; frozen cash-stake research math is unchanged.
import {ticketGoal} from './ticket-goal.mjs';
import {legDecimal,parlayPrice,applyProfitBoost} from './points-math.mjs';
export function fundingTerms({funding='cash',bonusStakeReturned=false}={}){
 if(!['cash','bonus'].includes(funding)||typeof bonusStakeReturned!=='boolean')throw new Error('Choose cash or a free bet and valid stake-return terms.');
 return {funding,bonusStakeReturned:funding==='bonus'&&bonusStakeReturned,stakeReturned:funding==='cash'||bonusStakeReturned};
}
export function cashWinnings(decimal,{stake=25,boost=0,...terms}={}){
 const f=fundingTerms(terms);stake=Number(stake);
 if(!Number.isFinite(stake)||stake<.01||stake>10000)throw new Error('Enter a stake or free-bet amount from $0.01 to $10,000.');
 return stake*(applyProfitBoost(decimal,boost)-(f.stakeReturned?0:1));
}
export function fundedTicketGoal({funding='cash',bonusStakeReturned=false,stake=25,returnGoal=200,legGoal=6,boost=0,legs=[],quoted=''}={}){
 const f=fundingTerms({funding,bonusStakeReturned});stake=Number(stake);returnGoal=Number(returnGoal);legGoal=Number(legGoal);boost=Number(boost);
 if(f.funding==='cash')return {...ticketGoal({stake,returnGoal,legGoal,boost,legs,quoted}),...f,cashOutlay:stake};
 if(!Number.isFinite(stake)||stake<.01||stake>10000||!Number.isFinite(returnGoal)||returnGoal<=0||returnGoal>1e7)throw new Error('Enter a valid free-bet amount and cash-winnings target.');
 if(!Number.isInteger(legGoal)||legGoal<1||legGoal>8)throw new Error('Choose a target of one to eight legs.');
 applyProfitBoost(2,boost);
 const requiredDecimal=1+Math.max(0,returnGoal-(f.stakeReturned?stake:0))/stake/(1+boost/100),product=legs.reduce((v,l)=>v*legDecimal(l),1),remainingSlots=Math.max(0,legGoal-legs.length);
 const payoutPace=remainingSlots?Math.max(1,requiredDecimal/product)**(1/remainingSlots):requiredDecimal**(1/legGoal),fullPrice=legs.length?parlayPrice(legs,quoted):null;
 const estimatedReturn=fullPrice?cashWinnings(fullPrice.decimal,{stake,boost,...f}):null;
 return {...f,stake,returnGoal,legGoal,boost,requiredDecimal,remainingSlots,payoutPace,estimatedReturn,returnMet:estimatedReturn!==null&&estimatedReturn+1e-8>=returnGoal,quoteUsed:fullPrice?.source==='quote',cashOutlay:0};
}
export const MOONSHOT_PRESET=Object.freeze({strategy:'moonshot',funding:'bonus',bonusStakeReturned:false,stake:5,returnGoal:500,legCount:6,minHit:20,minDecimal:1.5,positiveEdge:false,boost:0});
