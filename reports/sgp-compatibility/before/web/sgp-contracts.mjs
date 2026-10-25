// Production SGP boundary. Frozen multi-game research remains separate.
import {contractKey,playerStatKey} from './candidate-pool.mjs';
export function assertSGP(legs,{book,gameId,legCount,lockedLegs=[]}={}){
 if(!Array.isArray(legs)||!legs.length||legs.length!==legCount)throw new Error('Generated SGP must contain the exact requested leg count.');
 if(new Set(legs.map(l=>l.gameId)).size!==1||legs.some(l=>l.gameId!==gameId))throw new Error('Generated SGP contains mixed games or differs from its matchup.');
 if(legs.some(l=>l.book!==book))throw new Error('Generated SGP contains mixed sportsbooks.');
 if(new Set(legs.map(playerStatKey)).size!==legs.length)throw new Error('Generated SGP contains duplicate or conflicting player/stat thresholds.');
 const keys=new Set(legs.map(contractKey));
 if(lockedLegs.some(l=>!keys.has(contractKey(l))))throw new Error('Generated SGP is missing a locked selection.');
 return legs;
}
