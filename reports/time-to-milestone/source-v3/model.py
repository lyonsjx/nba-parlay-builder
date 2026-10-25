"""Constrained offline multitask probabilities. No production importer."""
import numpy as np
CHECKPOINTS=np.array([12.,24.,36.,43.,46.,47.,48.])
LAMBDAS=(0.,.1,.5,1.)
SEED=20261025

def sigmoid(z):return 1/(1+np.exp(-np.clip(z,-30,30)))
def softmax(a):
 q=np.exp(a-a.max(axis=1,keepdims=True));return q/q.sum(axis=1,keepdims=True)
def logloss(y,p):
 p=np.clip(p,1e-8,1-1e-8);return -y*np.log(p)-(1-y)*np.log1p(-p)
def predictions(X,base,beta,W):
 p=sigmoid(np.log(base/(1-base))+X@beta);q=softmax(X@W);F=p[:,None]*np.cumsum(q,axis=1)[:,:-1]
 return p,q,F

def objective(theta,X,base,y,Z,lam,ridge=.01):
 d=X.shape[1];beta=theta[:d];W=theta[d:].reshape(d,8);p,q,F=predictions(X,base,beta,W)
 value=np.mean(logloss(y,p))+lam*np.mean(logloss(Z,F))+ridge/2*(np.sum(beta[1:]**2)+np.sum(W[1:]**2))
 dz=p-y;dq=np.zeros_like(q)
 if lam:
  F=np.clip(F,1e-8,1-1e-8);G=np.cumsum(q,axis=1)[:,:-1];df=(F-Z)/(F*(1-F))*lam/7
  dz=dz+np.sum(df*G,axis=1)*p*(1-p)
  # d cumulative-softmax / d each bin logit; F(t) cannot decrease.
  mask=(np.arange(8)[None,:]<=np.arange(7)[:,None]).astype(float)
  dq=q*(p[:,None]*(df@mask)-np.sum(df*p[:,None]*G,axis=1)[:,None])
 gb=X.T@dz/len(y);gW=X.T@dq/len(y);gb[1:]+=ridge*beta[1:];gW[1:]+=ridge*W[1:]
 return float(value),np.concatenate([gb,gW.ravel()])

def train(X,base,y,times,lam,steps=350,ridge=.01):
 if len(y)<100 or X.shape[0]!=len(y) or np.any((base<=0)|(base>=1)):raise ValueError('Insufficient or invalid training cohort')
 mean=X.mean(axis=0);sd=X.std(axis=0);mean[0]=0;sd[0]=1;sd=np.maximum(sd,1e-6);A=(X-mean)/sd
 Z=((times[:,None]<=CHECKPOINTS[None,:])&(y[:,None]==1)).astype(float)
 bins=np.searchsorted(CHECKPOINTS,times[y==1],side='left');freq=np.bincount(bins,minlength=8)+.5;freq=freq/freq.sum()
 theta=np.zeros(A.shape[1]*9);theta[A.shape[1]:].reshape(A.shape[1],8)[0]=np.log(freq)
 m=np.zeros_like(theta);v=np.zeros_like(theta)
 for step in range(1,steps+1):
  loss,g=objective(theta,A,base,y,Z,lam,ridge);m=.9*m+.1*g;v=.999*v+.001*g*g;theta-=.025*(m/(1-.9**step))/(np.sqrt(v/(1-.999**step))+1e-8)
  if not np.isfinite(loss) or not np.all(np.isfinite(theta)):raise ValueError('Nonfinite research fit')
 d=A.shape[1]
 return {'lambda':lam,'ridge':ridge,'steps':steps,'mean':mean.tolist(),'sd':sd.tolist(),'beta':theta[:d].tolist(),'W':theta[d:].reshape(d,8).tolist(),'loss':loss,'seed':SEED,'baselineConditionalCDF':np.cumsum(freq)[:-1].tolist(),'pooledEmpiricalCDF':Z.mean(axis=0).tolist()}

def predict(model,X,base):
 A=(X-np.array(model['mean']))/np.array(model['sd']);p,q,F=predictions(A,base,np.array(model['beta']),np.array(model['W']))
 if np.any(np.diff(F,axis=1)<-1e-10) or np.any(F>p[:,None]+1e-10):raise ValueError('Invalid completion CDF')
 return p,F

def metrics(y,p):
 result={'n':len(y),'brier':float(np.mean((p-y)**2)) if len(y) else None,'logLoss':float(np.mean(logloss(y,p))) if len(y) else None,'calibration':[]}
 for lo,hi in [(0,.5),(.5,.7),(.7,.8),(.8,.9),(.9,1.00001)]:
  mask=(p>=lo)&(p<hi);n=int(mask.sum());result['calibration'].append({'range':[lo,min(1,hi)],'n':n,'predicted':float(p[mask].mean()) if n else None,'observed':float(y[mask].mean()) if n else None})
 result['ece']=sum(c['n']*abs(c['predicted']-c['observed']) for c in result['calibration'] if c['n'])/len(y) if len(y) else None
 return result

def paired(y,a,b,dates,reps=1000):
 dates=np.asarray(dates);groups=sorted(set(dates));rng=np.random.default_rng(SEED);n=np.array([(dates==g).sum() for g in groups]);db=np.array([np.sum((b[dates==g]-y[dates==g])**2-(a[dates==g]-y[dates==g])**2) for g in groups]);dl=np.array([np.sum(logloss(y[dates==g],b[dates==g])-logloss(y[dates==g],a[dates==g])) for g in groups]);draw=rng.integers(0,len(groups),(reps,len(groups))) if groups else np.zeros((0,0),int)
 def ci(v):return [float(q) for q in np.quantile(v[draw].sum(1)/n[draw].sum(1),[.025,.975])] if groups else None
 return {'dates':len(groups),'n':len(y),'candidateMinusBaselineBrier':float(db.sum()/n.sum()) if groups else None,'brier95':ci(db),'candidateMinusBaselineLogLoss':float(dl.sum()/n.sum()) if groups else None,'logLoss95':ci(dl),'grouping':'NBA game date; all thresholds/players within a date stay together','repetitions':reps}


def paired_loss(delta,dates,reps=1000):
 dates=np.asarray(dates);groups=sorted(set(dates));rng=np.random.default_rng(SEED)
 if not groups:return {'n':0,'dates':0,'meanDifference':None,'ci95':None}
 n=np.array([(dates==g).sum() for g in groups]);d=np.array([delta[dates==g].sum() for g in groups]);draw=rng.integers(0,len(groups),(reps,len(groups)))
 return {'n':len(delta),'dates':len(groups),'meanDifference':float(d.sum()/n.sum()),'ci95':np.quantile(d[draw].sum(1)/n[draw].sum(1),[.025,.975]).tolist(),'grouping':'game date; every player, milestone and checkpoint stays together'}
