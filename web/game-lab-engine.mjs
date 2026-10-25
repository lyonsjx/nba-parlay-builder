// Experimental simulation only. Imported by a dedicated worker and offline tests.
export const VERSION='game-lab-count-copula-v1';
export const METRICS=['PTS','REB','AST','FG3M','MIN','PRA','PR','PA','RA'];
export function rng(seed){if(!Number.isInteger(seed)||seed<0||seed>4294967295)throw Error('Use an integer seed from 0 to 4294967295');let a=seed;return ()=>{a=(a+0x6D2B79F5)|0;let t=Math.imul(a^(a>>>15),1|a);t^=t+Math.imul(t^(t>>>7),61|t);return ((t^(t>>>14))>>>0)/4294967296;};}
export function normal(random){return Math.sqrt(-2*Math.log(Math.max(1e-12,random())))*Math.cos(2*Math.PI*random());}
export function cdf(x){const z=Math.abs(x),t=1/(1+.2316419*z),p=Math.exp(-z*z/2)/Math.sqrt(2*Math.PI)*t*(.319381530+t*(-.356563782+t*(1.781477937+t*(-1.821255978+t*1.330274429))));return x>=0?1-p:p;}
export function wilson(k,n){if(!n)return [null,null];const z=1.95996398454,p=k/n,d=1+z*z/n,m=(p+z*z/(2*n))/d,s=z*Math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d;return [Math.max(0,m-s),Math.min(1,m+s)];}
const fields=['MIN','PTS','REB','AST','FG3M'];
export function validate(input,n){
 if(![1000,5000,10000].includes(n))throw Error('Interactive runs are limited to 1,000, 5,000 or 10,000 draws');
 if(input?.version!==VERSION||input.model?.version!==VERSION||JSON.stringify(input.model.components)!==JSON.stringify(['MIN','NON3','REB','AST','FG3M']))throw Error('Unsupported simulation/dependence version');
 if(!input.game?.id||!/^\d{4}-\d{2}-\d{2}$/.test(input.cutoff)||input.model.trainedThrough>=input.cutoff)throw Error('Invalid prediction cutoff');
 if(!Array.isArray(input.players)||input.players.length<1||input.players.length>16||new Set(input.players.map(p=>p.id)).size!==input.players.length)throw Error('Use one to 16 unique supported players');
 const sides=new Set([input.game.away.abbreviation,input.game.home.abbreviation]);
 for(const kind of ['player','team','game']){const m=input.model.factors?.[kind];if(!Array.isArray(m)||m.length!==5||m.some(r=>!Array.isArray(r)||r.length!==5||r.some(v=>!Number.isFinite(v))))throw Error('Unsupported dependence structure');}
 for(let j=0;j<5;j++){const variance=['player','team','game'].reduce((a,k)=>a+input.model.factors[k][j].reduce((b,v)=>b+v*v,0),0);if(Math.abs(variance-1)>1e-6)throw Error('Unnormalized dependence structure');}
 for(const p of input.players){
  if(!sides.has(p.team)||!Array.isArray(p.games)||p.games.length<10||p.games.length>200||p.weights?.length!==p.games.length||p.weights.some(w=>!Number.isFinite(w)||w<0)||Math.abs(p.weights.reduce((a,b)=>a+b,0)-1)>1e-8)throw Error('Missing history or invalid team/weights');
  if(p.games.some(g=>g.date>=input.cutoff||fields.some(k=>!Number.isFinite(g[k])||g[k]<0)||g.MIN<=0||g.MIN>80||fields.slice(1).some(k=>!Number.isInteger(g[k]))||g.PTS<3*g.FG3M))throw Error('Invalid or future player history');
 }
}
function marginal(p,j){const values=p.games.map((g,i)=>[j===0?g.MIN:j===1?g.PTS-3*g.FG3M:g[['MIN','NON3','REB','AST','FG3M'][j]],p.weights[i]]).sort((a,b)=>a[0]-b[0]);let c=0;const bounds=values.map(v=>(c+=v[1]));bounds[bounds.length-1]=1;return u=>{let a=0,b=bounds.length-1;while(a<b){const m=(a+b)>>>1;if(bounds[m]<u)a=m+1;else b=m;}return values[a][0];};}
const mul=(matrix,z)=>matrix.map(row=>row.reduce((a,v,i)=>a+v*z[i],0));
export async function simulate(input,{n=5000,seed=20261025,onProgress=()=>{},cancelled=()=>false,yieldTask=()=>new Promise(r=>setTimeout(r,0))}={}){
 validate(input,n);const random=rng(seed),f=input.model.factors,players=[...input.players].sort((a,b)=>a.id.localeCompare(b.id)),teams=[...new Set(players.map(p=>p.team))].sort(),normal5=()=>Array.from({length:5},()=>normal(random));
 const series=Object.fromEntries(players.map(p=>[p.id,Object.fromEntries(fields.map(k=>[k,new Float32Array(n)]))])),marginals=Object.fromEntries(players.map(p=>[p.id,Array.from({length:5},(_,j)=>marginal(p,j))]));
 const start=performance.now();
 for(let s=0;s<n;s++){
  if(s%128===0){if(cancelled())throw Error('Simulation cancelled');onProgress(s/n);await yieldTask();}
  const game=mul(f.game,normal5()),team=Object.fromEntries(teams.map(t=>[t,mul(f.team,normal5())]));
  for(const p of players){const individual=mul(f.player,normal5()),v=marginals[p.id].map((q,j)=>q(cdf(game[j]+team[p.team][j]+individual[j]))),a=series[p.id];a.MIN[s]=v[0];a.PTS[s]=v[1]+3*v[4];a.REB[s]=v[2];a.AST[s]=v[3];a.FG3M[s]=v[4];}
 }
 onProgress(1);return {version:VERSION,n,seed,series,durationMs:performance.now()-start,inputKey:input.inputKey||'',players:players.map(p=>p.id)};
}
export function stat(result,pid,metric,s){const x=result.series[pid];if(!x)throw Error('Selected player has no simulated history');if(metric==='PRA')return x.PTS[s]+x.REB[s]+x.AST[s];if(metric==='PR')return x.PTS[s]+x.REB[s];if(metric==='PA')return x.PTS[s]+x.AST[s];if(metric==='RA')return x.REB[s]+x.AST[s];if(!x[metric])throw Error('Unsupported stat');return x[metric][s];}
export function checkLegs(input,legs){
 if(!Array.isArray(legs)||legs.length<1||legs.length>8)throw Error('Use one to eight research legs');
 const seen=new Set();for(const l of legs){if(String(l.gameId)!==String(input.game.id))throw Error('Every leg must belong to the selected game');if(!input.players.some(p=>p.id===String(l.playerId)))throw Error('A selected player has no supported history; no partial ticket was graded');if(!METRICS.includes(l.metric)||!Number.isInteger(l.threshold)||l.threshold<1||l.threshold>150)throw Error('Use valid whole-number research milestones from 1 to 150');const key=[l.playerId,l.metric,l.threshold].join(':');if(seen.has(key))throw Error('Duplicate milestone in research ticket');seen.add(key);}
}
export function bayesian(input,leg){
 if(leg.metric==='MIN')return null;const p=input.players.find(p=>p.id===String(leg.playerId));if(!p)return null;const meta=p.meta;if(!meta||meta.currentN+meta.priorN!==p.games.length)return null;
 const value=g=>leg.metric==='PRA'?g.PTS+g.REB+g.AST:leg.metric==='PR'?g.PTS+g.REB:leg.metric==='PA'?g.PTS+g.AST:leg.metric==='RA'?g.REB+g.AST:g[leg.metric];
 const c=p.games.slice(0,meta.currentN),pr=p.games.slice(meta.currentN),ch=c.filter(g=>value(g)>=leg.threshold).length,ph=pr.filter(g=>value(g)>=leg.threshold).length,s=meta.priorStrength;
 const a=s?(ph+.5)/(pr.length+1)*s:.5,b=s?(1-(ph+.5)/(pr.length+1))*s:.5;return (a+ch)/(a+b+c.length);
}
export function grade(input,result,legs){
 checkLegs(input,legs);const n=result.n,hits=legs.map(l=>Uint8Array.from({length:n},(_,s)=>+(stat(result,String(l.playerId),l.metric,s)>=l.threshold))),counts=new Uint32Array(legs.length+1);let wins=0;const individual=hits.map(h=>h.reduce((a,b)=>a+b,0)),bothFail=legs.map(()=>legs.map(()=>0));
 for(let s=0;s<n;s++){const k=hits.reduce((a,h)=>a+h[s],0);counts[k]++;if(k===legs.length)wins++;for(let i=0;i<legs.length;i++)for(let j=0;j<legs.length;j++)if(!hits[i][s]&&!hits[j][s])bothFail[i][j]++;}
 const refs=legs.map(l=>bayesian(input,l));return {wins,n,frequency:wins/n,mcInterval95:wilson(wins,n),individual:individual.map((k,i)=>({hits:k,frequency:k/n,bayesian:refs[i],mcInterval95:wilson(k,n)})),successfulLegs:[...counts],bothFail:bothFail.map(r=>r.map(k=>k/n)),failureDependence:bothFail.map((r,i)=>r.map((k,j)=>k/n-(1-individual[i]/n)*(1-individual[j]/n))),bayesianProduct:refs.every(p=>p!==null)?refs.reduce((a,b)=>a*b,1):null,note:'Experimental simulation frequency; Monte Carlo interval is numerical sampling error only. No sportsbook compatibility, executable price or payout is established.'};
}
export function distributions(result,pid,metric){const values=Array.from({length:result.n},(_,s)=>stat(result,pid,metric,s)).sort((a,b)=>a-b),q=p=>values[Math.min(values.length-1,Math.floor(p*(values.length-1)))],min=values[0],max=values.at(-1),width=Math.max(metric==='MIN'?.5:1,Math.ceil((max-min+1)/30));let bins=Array.from({length:Math.floor((max-min)/width)+1},(_,i)=>({from:min+i*width,to:min+(i+1)*width,count:0}));for(const v of values)bins[Math.min(bins.length-1,Math.floor((v-min)/width))].count++;return {mean:values.reduce((a,b)=>a+b,0)/values.length,p10:q(.1),median:q(.5),p90:q(.9),min,max,bins};}
