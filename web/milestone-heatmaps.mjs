import {selectWindow,uniqueGames,displayPriceState,explorerURL} from './player-explorer.mjs';
export const WINDOWS=[['5','Last 5'],['10','Last 10'],['20','Last 20'],['current','Current season'],['previous','Previous season']];
export const THRESHOLDS={PTS:Array.from({length:10},(_,i)=>(i+1)*5),REB:Array.from({length:10},(_,i)=>(i+1)*2),AST:Array.from({length:8},(_,i)=>(i+1)*2),FG3M:Array.from({length:8},(_,i)=>i+1)};
const finite=v=>typeof v==='number'&&Number.isFinite(v),valid=g=>/^\d{10}$/.test(String(g?.id))&&/^\d{4}-\d{2}-\d{2}$/.test(g.date)&&['W','L'].includes(g.result)&&['home','away'].includes(g.venue)&&finite(g.MIN)&&g.MIN>0&&g.MIN<=80&&Object.keys(THRESHOLDS).every(m=>Number.isInteger(g[m])&&g[m]>=0)&&g.PTS>=3*g.FG3M;
export function cleanProfile(profile,cutoff){
 const current=uniqueGames((profile.current||[]).filter(g=>valid(g)&&g.date<cutoff),[]),ids=new Set(current.map(g=>g.id));
 const previous=uniqueGames((profile.previous||[]).filter(g=>valid(g)&&g.date<cutoff&&!ids.has(g.id)),[]);
 return {...profile,current,previous};
}
export function targetsFor(profile,metric){
 if(!THRESHOLDS[metric])throw Error('Unsupported NBA statistic.');
 const offered=(profile.markets||[]).filter(r=>r.metric===metric&&Number.isInteger(r.threshold)&&r.threshold>0&&r.threshold<=200).map(r=>r.threshold);
 return [...new Set([...THRESHOLDS[metric],...offered])].sort((a,b)=>a-b);
}
export function aggregate(profile,metric,targets,venue='all'){
 if(!THRESHOLDS[metric]||!['all','home','away'].includes(venue))throw Error('Unsupported heatmap selection.');
 return targets.map(target=>({target,cells:Object.fromEntries(WINDOWS.map(([w])=>{
  const gs=selectWindow(profile,w,venue),n=gs.length,hits=gs.filter(g=>g[metric]>=target).length;
  return [w,{n,hits,percent:n?100*hits/n:null,from:n?gs.at(-1).date:null,through:n?gs[0].date:null}];
 }))}));
}
export function heatmapURL(player,base){const u=explorerURL(player,base);return u?u+'&panel=heatmap#milestone-heatmaps':'';}
export function marketURL(row){
 if(!/^\d{10}$/.test(String(row.gameId))||!/^\d{1,8}$/.test(String(row.playerId))||!['fanduel','bet365'].includes(row.book)||!THRESHOLDS[row.metric]||!row.id)return '';
 return '/?'+new URLSearchParams({view:'builder',player:row.playerId,game:row.gameId,book:row.book,prop:row.metric,marketContract:row.id})+'#points-title';
}
export function offered(row,game,now=Date.now()){return !!row&&Number.isInteger(row.american)&&Math.abs(row.american)>=100&&['current','in-play'].includes(displayPriceState(row,game,now));}
export function comparison(cell,row){const p=row?.productionEstimate?.estimatedHit;return finite(p)&&p>=0&&p<=100?{bayesian:p,difference:cell.n?cell.percent-p:null}:null;}
export function intensity(percent){return percent==null?'missing':percent>=90?'v90':percent>=70?'v70':percent>=50?'v50':percent>=30?'v30':'v0';}
export class HeatmapCache{
 constructor(storage=null,max=12){this.storage=storage;this.max=max;this.entries=new Map();this.hits=0;this.misses=0;try{const a=JSON.parse(storage?.getItem('courtside-milestone-heatmaps-v1')||'[]');if(Array.isArray(a))for(const [k,v] of a.slice(-max))if(typeof k==='string'&&Array.isArray(v))this.entries.set(k,v);}catch{}}
 get(profile,metric,targets,venue,cutoff){
  const p=cleanProfile(profile,cutoff),key=JSON.stringify([String(p.id),metric,targets,venue,cutoff,p.current,p.previous]);
  if(this.entries.has(key)&&this.entries.get(key).length===targets.length&&this.entries.get(key).every((r,i)=>r?.target===targets[i]&&WINDOWS.every(([w])=>{const c=r.cells?.[w];return c&&Number.isInteger(c.n)&&c.n>=0&&Number.isInteger(c.hits)&&c.hits>=0&&c.hits<=c.n&&c.percent===(c.n?100*c.hits/c.n:null);}))){this.hits++;const v=this.entries.get(key);this.entries.delete(key);this.entries.set(key,v);return v;}
  this.misses++;const value=aggregate(p,metric,targets,venue);this.entries.set(key,value);while(this.entries.size>this.max)this.entries.delete(this.entries.keys().next().value);
  try{this.storage?.setItem('courtside-milestone-heatmaps-v1',JSON.stringify([...this.entries]));}catch{}
  return value;
 }
}
