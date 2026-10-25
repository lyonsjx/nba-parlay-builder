export const now=Date.parse('2026-10-22T18:00:00Z');
export function leg(id,changes={}){
 const recommendation={status:'ready',eligible:true,estimatedHit:80,lower:65,upper:90,edge:10,evidence:'Moderate',...changes.recommendation};
 return {id,book:'fanduel',name:'Player '+id,playerId:id,gameId:'g1',gameLabel:'AAA @ BBB',metric:'PTS',threshold:20,
  american:100,decimal:2,gameStatus:1,checkedAt:new Date(now).toISOString(),startsAt:'2026-10-22T23:00:00Z',...changes,recommendation};
}
export const game=(id='g1',changes={})=>({id,status:1,startsAt:'2026-10-22T23:00:00Z',...changes});
export const board=(metric,rows,changes={})=>({game:game(),season:'2025-26',seasonType:'Regular Season',book:'fanduel',metric,rows,status:'ready',...changes});
export const poolOptions={games:[game()],season:'2025-26',seasonType:'Regular Season',book:'fanduel',now};
