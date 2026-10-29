export const METRICS={PTS:'Points',REB:'Rebounds',AST:'Assists',FG3M:'Threes'};
export function explorerURL(player={},base=typeof location==='undefined'?'https://courtside.invalid/':location.href){
 const old=new URL(base,'https://courtside.invalid'),q=old.searchParams,id=String(player.playerId??player.id??'');
 if(!/^\d{1,8}$/.test(id))return '';
 q.delete('playerDetail');
 const book=player.book||q.get('book')||'fanduel',game=String(player.gameId||q.get('game')||'');
 const params=new URLSearchParams({player:id,book:['fanduel','bet365'].includes(book)?book:'fanduel',metric:METRICS[player.metric]?player.metric:METRICS[q.get('prop')]?q.get('prop'):'PTS',return:old.pathname+old.search+old.hash});
 if(/^\d{10}$/.test(game))params.set('game',game);
 const threshold=Number(player.threshold);
 if(Number.isInteger(threshold)&&threshold>0&&threshold<=150)params.set('target',String(threshold));
 if(player.id&&String(player.id).includes(':'))params.set('contract',String(player.id));
 if(player.fromSlip){params.set('from','slip');if(player.id)params.set('replace',String(player.id));}
 if(player.compare)params.set('mode','compare');
 return '/player-explorer.html?'+params;
}
export function uniqueGames(current=[],previous=[]){const seen=new Set();return [...current,...previous].filter(g=>{if(seen.has(g.id))return false;seen.add(g.id);return true;}).sort((a,b)=>b.date.localeCompare(a.date)||String(b.id).localeCompare(String(a.id)));}
export function selectWindow(profile,window='10',venue='all'){
 const rows=window==='current'?profile.current:window==='previous'?profile.previous:uniqueGames(profile.current,profile.previous);
 const filtered=rows.filter(g=>venue==='all'||g.venue===venue);return ['5','10','20'].includes(String(window))?filtered.slice(0,Number(window)):filtered;
}
export function summary(games,metric,target){
 const values=games.map(g=>g[metric]).filter(v=>Number.isFinite(v)&&v>=0),minutes=games.map(g=>g.MIN).filter(Number.isFinite),n=values.length,sorted=[...values].sort((a,b)=>a-b),mean=n?values.reduce((a,b)=>a+b,0)/n:null;
 const hits=values.filter(v=>v>=target).length;
 return {n,mean,median:n?(sorted[Math.floor((n-1)/2)]+sorted[Math.floor(n/2)])/2:null,sd:n>1?Math.sqrt(values.reduce((s,v)=>s+(v-mean)**2,0)/(n-1)):null,hits,hitRate:n?100*hits/n:null,minutes:minutes.length?minutes.reduce((a,b)=>a+b,0)/minutes.length:null};
}
export function splits(profile,metric,target){const g=uniqueGames(profile.current,profile.previous);return {home:summary(g.filter(g=>g.venue==='home'),metric,target),away:summary(g.filter(g=>g.venue==='away'),metric,target),h2h:summary(g.filter(g=>g.opponent===profile.opponent),metric,target)};}
export function returnURL(value){if(!value?.startsWith('/')||value.startsWith('//'))return '/';try{const u=new URL(value,'https://courtside.invalid');return u.origin==='https://courtside.invalid'?u.pathname+u.search+u.hash:'/';}catch{return '/';}}
export function displayPriceState(row,game,now=Date.now()){
 if(!['current','in-play'].includes(row.priceState))return row.priceState;
 const at=Date.parse(row.priceAt),tip=Date.parse(game?.startsAt),age=now-at;
 if(!Number.isFinite(at)||age < -120000||age>900000||game?.status===3||(now>=tip&&at<tip))return 'saved';
 return now>=tip?'in-play':row.priceState;
}

export function buttonResearchURL(dataset,base){return explorerURL({playerId:dataset.profile||dataset.research,metric:dataset.profileMetric,gameId:dataset.explorerGame,book:dataset.explorerBook,threshold:dataset.researchTarget,id:dataset.researchContract,fromSlip:dataset.researchFrom==='slip',compare:dataset.researchCompare==='true'},base);}
