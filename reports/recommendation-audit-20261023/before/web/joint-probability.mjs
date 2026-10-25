export const JOINT_MODEL_ID='independence-baseline-v1';

export function milestoneProbability(leg,field='estimatedHit'){
 const value=leg?.recommendation?.[field];
 if(!Number.isFinite(value)||value<0||value>100)throw new Error(`Missing or invalid ${field} probability for ${leg?.name||'a selection'}.`);
 return value/100;
}

// Replace this interface with a chronologically validated dependency model.
// No pairwise lifts or arbitrary correlation discounts enter this baseline.
export function estimateJointProbability(legs,context={}){
 if(!Array.isArray(legs)||!legs.length||legs.length>8)throw new Error('Joint evaluation requires one to eight selections.');
 const probabilities=legs.map(leg=>milestoneProbability(leg,context.probabilityField||'estimatedHit'));
 const warnings=['Individual probability calibration does not establish combined probability calibration.'];
 if(new Set(legs.map(l=>l.gameId)).size<legs.length)warnings.push('Same-game selections may be dependent; their joint probability and sportsbook price can differ.');
 if(new Set(legs.map(l=>String(l.playerId||l.name))).size<legs.length)warnings.push('Multiple stats from the same player share minutes, role and game conditions.');
 return {probability:probabilities.reduce((p,value)=>p*value,1),individualProbabilities:probabilities,
  modelId:JOINT_MODEL_ID,validationStatus:'unvalidated',
  assumptions:['All selected milestone outcomes are treated as independent.','Individual estimates remain the existing pregame Bayesian season blend.'],warnings};
}
