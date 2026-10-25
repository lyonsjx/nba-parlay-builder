"""Offline count/exposure copula research. No production importer or trainer."""
from collections import defaultdict
from statistics import NormalDist
import hashlib,json,math,random
import numpy as np
from joint_models import project_psd
from recommendations import role_context,posterior_parameters
COMPONENTS=('MIN','NON3','REB','AST','FG3M')
VERSION='game-lab-count-copula-v1'

from game_lab_data import valid,prepare_history
def vector(g):return np.array([g['MIN'],g['PTS']-3*g['FG3M'],g['REB'],g['AST'],g['FG3M']],float)
def history(current,prior,day,team):
    rows,w,meta=prepare_history(current,prior,day,team)
    return rows,np.array(w),meta
def residuals(logs,prior,through=None):
    timeline=defaultdict(list)
    for pid,gs in logs.items():
        for g in gs:
            if through is None or g['date']<=through:timeline[g['date']].append((pid,g))
    past=defaultdict(list);out=[]
    for day,entries in sorted(timeline.items()):
        for pid,g in entries:
            if not valid(g):continue
            try:rows,w,_=history(past[pid],prior.get(pid,[]),day,g['team'])
            except ValueError:continue
            if np.dot(w,[x['MIN'] for x in rows])<20:continue
            X=np.array([vector(r) for r in rows]);value=vector(g);z=[]
            for j in range(5):
                lo=w[X[:,j]<value[j]].sum();hi=w[X[:,j]<=value[j]].sum()
                seed=int(hashlib.sha256(f'{VERSION}:{g["id"]}:{pid}:{j}'.encode()).hexdigest()[:16],16)
                u=lo+random.Random(seed).random()*(hi-lo)
                z.append(NormalDist().inv_cdf(float(np.clip(u,1e-5,1-1e-5))))
            out.append({'gameId':g['id'],'date':day,'playerId':pid,'team':g['team'],'z':z})
        for pid,g in entries:past[pid].append(g)
    return out

def fit(rows,shrinkage=1):
    if len(rows)<100 or len({r['gameId'] for r in rows})<30:raise ValueError('Unsupported dependence fit')
    Z=np.array([r['z'] for r in rows]);Z=(Z-Z.mean(0))/np.maximum(Z.std(0),1e-8)
    own=Z.T@Z/len(Z);same=np.zeros((5,5));opp=np.zeros((5,5));ns=no=0;games=defaultdict(list)
    for r,z in zip(rows,Z):games[r['gameId']].append((r,z))
    for entries in games.values():
        for i,(a,za) in enumerate(entries):
            for b,zb in entries[i+1:]:
                cross=(np.outer(za,zb)+np.outer(zb,za))/2
                if a['team']==b['team']:same+=cross;ns+=1
                else:opp+=cross;no+=1
    if min(ns,no)<100:raise ValueError('Unsupported team/opponent dependence')
    game=project_psd(opp/no);team=project_psd(same/ns-game);individual=project_psd(own-game-team,1e-8)
    norm=np.sqrt(np.diag(game+team+individual));base=[m/np.outer(norm,norm) for m in (individual,team,game)]
    covs=[shrinkage*base[0]+(1-shrinkage)*np.eye(5),shrinkage*base[1],shrinkage*base[2]]
    def factor(m):
        values,vectors=np.linalg.eigh(m);return (vectors*np.sqrt(np.maximum(values,0))).tolist()
    return {'version':VERSION,'components':list(COMPONENTS),'factors':dict(zip(('player','team','game'),map(factor,covs))),'covariance':dict(zip(('player','team','game'),[m.tolist() for m in covs])),
      'shrinkage':shrinkage,'trainedThrough':max(r['date'] for r in rows),'trainingRows':len(rows),'trainingGames':len(games),'teammatePairs':ns,'opponentPairs':no,
      'scope':'Game Lab research only; not registered, not a production or shadow predictor','limitations':['Conditional on all players appearing; no injury/lineup model.','League-pooled latent game conditions are not measured pace.','No team box-score conservation or lineup-minute constraints.','Empirical tails cannot exceed earlier component support.','PSD projection may remove negative inter-player dependence.']}

def simulate(model,players,n=1000,seed=1):
    ndtr=np.vectorize(lambda x:.5*(1+math.erf(x/math.sqrt(2))))
    rng=np.random.default_rng(seed);f={k:np.array(v) for k,v in model['factors'].items()};game=rng.standard_normal((n,5))@f['game'].T;teams={t:rng.standard_normal((n,5))@f['team'].T for t in sorted({p['team'] for p in players})};out={}
    for p in sorted(players,key=lambda p:p['id']):
        X=np.array([vector(g) for g in p['games']]);w=np.array(p['weights']);u=ndtr(game+teams[p['team']]+rng.standard_normal((n,5))@f['player'].T);result=np.empty((n,5))
        for j in range(5):
            idx=np.argsort(X[:,j],kind='stable');cdf=np.cumsum(w[idx]);cdf[-1]=1;result[:,j]=X[idx[np.minimum(np.searchsorted(cdf,u[:,j]),len(idx)-1)],j]
        out[p['id']]={'MIN':result[:,0],'PTS':result[:,1]+3*result[:,4],'REB':result[:,2],'AST':result[:,3],'FG3M':result[:,4]}
    return out
