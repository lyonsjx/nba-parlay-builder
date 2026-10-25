export function statsStale(snapshot,now=Date.now()){
 const checked=Date.parse(snapshot?.fetchedAt);
 return !snapshot||snapshot.stale||!Number.isFinite(checked)||checked>now+120000||(snapshot.game?.status===2&&now-checked>90000);
}
export function liveProgress(snapshot,row,now=Date.now()){
 if(!snapshot||snapshot.gameId!==row.gameId||snapshot.game?.status===1)return null;
 const player=snapshot.players?.[row.playerId],value=player?.metrics?.[row.metric||'PTS'];
 const stale=statsStale(snapshot,now),final=snapshot.game?.status===3;
 if(!Number.isFinite(value)||value<0)return {value:null,stale,player,progress:player?.didNotPlay?(final?'Did not play':'No stats yet'):'Stats unavailable'};
 const needed=Math.max(0,Number(row.threshold)-value);
 return {value,needed,stale,final,player,progress:needed===0?'Target reached':final?`${needed} short`:`Needs ${needed} more`};
}
export function gamePhase(snapshot){
 const game=snapshot?.game;
 if(!game)return '';
 if(game.status===3)return 'Final';
 if(game.status===1)return game.statusText||'Pregame';
 if(game.halftime)return 'Halftime';
 const period=Number(game.period);
 return (period>4?(period===5?'OT':`${period-4}OT`):period>0?`Q${period}`:'In progress')+(game.clock?' · '+game.clock:'');
}
