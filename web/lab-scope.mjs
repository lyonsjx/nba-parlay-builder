export const scopeKey=s=>s?`${s.book}|${s.game}`:'';
export const scopeStillCurrent=(a,b)=>!!a&&!!b&&scopeKey(a)===scopeKey(b);
export function scopedRun(report,scope){
 const run=report?.run;
 if(!scope?.game||report?.book!==scope.book||report?.gameId!==scope.game||run?.book!==scope.book||run?.gameId!==scope.game||run.games?.length!==1||run.games[0].gameId!==scope.game)return null;
 const r=run.games[0].result;
 if([r.primary,...r.alternatives||[]].filter(Boolean).some(t=>t.legs.some(l=>l.gameId!==scope.game||l.book!==scope.book)))return null;
 return run;
}
