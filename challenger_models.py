"""Small regularized offset corrections. Research artifacts only, no activation."""
import numpy as np

def logit(p):
 p=np.clip(p,1e-9,1-1e-9);return np.log(p)-np.log1p(-p)
def design(d,family):
 names=['baseline_logit'];xs=[logit(d['p'])]
 if family=='structure':
  for i,name in enumerate(d['featureNames']):
   if name=='baselineLogit':continue
   xs.append(d['X'][:,i]);names.append(name)
 elif family!='calibration':raise ValueError('Unknown candidate family')
 return np.column_stack(xs),names

def fit(d,family,ridge):
 if ridge not in (.01,.1):raise ValueError('Unsupported regularization')
 raw,names=design(d,family);y=d['y'];n=len(y)
 if n<100 or not np.isfinite(raw).all():raise ValueError('Insufficient or invalid training data')
 if d['family']=='joint':
  unique,idx,counts=np.unique(d['date'],return_inverse=True,return_counts=True);weights=1/counts[idx];weights=weights/weights.sum()
 else:weights=np.full(n,1/n)
 mean=weights@raw;scale=np.sqrt(weights@((raw-mean)**2));scale[scale<1e-8]=1
 x=np.column_stack([np.ones(n),(raw-mean)/scale]);off=logit(d['p']);b=np.zeros(x.shape[1]);pen=np.full(len(b),ridge);pen[0]=ridge/10
 def objective(v):
  eta=off+x@v;return float(weights@(np.logaddexp(0,eta)-y*eta)+.5*np.sum(pen*v*v))
 converged=False
 for step in range(60):
  p=1/(1+np.exp(-np.clip(off+x@b,-40,40)));g=x.T@(weights*(p-y))+pen*b;h=x.T@((weights*p*(1-p))[:,None]*x)+np.diag(pen+1e-10)
  delta=np.linalg.solve(h,g);rate=1.;old=objective(b)
  while True:
   candidate=b-rate*delta;candidate[1]=max(candidate[1],-.95*scale[0])
   if objective(candidate)<=old+1e-14 or rate<1e-9:break
   rate/=2
  change=np.max(abs(candidate-b));b=candidate
  if change<1e-8:converged=True;break
 if not converged:raise ValueError('Candidate did not converge; no registration')
 return {'family':family,'ridge':ridge,'names':names,'mean':mean.tolist(),'scale':scale.tolist(),'coefficients':b.tolist(),'trainingRows':n,'iterations':step+1,'converged':True,
 'weighting':'equal date mass' if d['family']=='joint' else 'equal representative appearance mass','minimumBaselineLogitSlope':.05}

def predict(model,d):
 raw,names=design(d,model['family'])
 if names!=model['names']:raise ValueError('Feature schema mismatch')
 mean=np.array(model['mean']);scale=np.array(model['scale']);b=np.array(model['coefficients'])
 if not np.isfinite(np.r_[mean,scale,b]).all() or np.any(scale<=0):raise ValueError('Invalid candidate parameters')
 p=1/(1+np.exp(-np.clip(logit(d['p'])+np.column_stack([np.ones(len(raw)),(raw-mean)/scale])@b,-40,40)))
 if d['family']=='joint':
  lo=np.array([max(0,sum(l['probability'] for l in r['legs'])-len(r['legs'])+1) for r in d['rows']]);hi=np.array([min(l['probability'] for l in r['legs']) for r in d['rows']]);p=np.clip(p,lo,hi)
 return p
