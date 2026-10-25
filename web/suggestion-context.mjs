// Presentation scope only. Full-slate research/optimizer aggregation is unchanged.
export function selectedSuggestionBoards(boards,state,metrics=[state.prop]){
 if(!state.game)return [];
 return [...boards].filter(b=>b.game?.id===state.game&&b.season===state.season&&b.seasonType===state.type&&(b.book||'fanduel')===state.book&&metrics.includes(b.metric));
}
export function selectedSuggestionRows(boards,state){
 return selectedSuggestionBoards(boards,state).flatMap(b=>(b.rows||[]).filter(r=>r.gameId===state.game&&r.book===state.book&&r.metric===b.metric));
}
