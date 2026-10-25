"""Constrained minutes regressions, empirical uncertainty and probability corrections."""
from collections import defaultdict
import numpy as np
from contextual_model import logit
from expected_minutes_data import FEATURES,BASELINES
RIDGES=(.01,.1,1.)
METHODS=('ridge','huber')
PROB_RIDGES=(.001,.01,.1)
PROB_METHODS=('calibration','role_only','minutes_point','minutes_uncertainty','context_refit','combined')
QGRID=np.arange(.05,1,.1)
UNC_NAMES=('minutes_tanh_mean','minutes_tanh_squared_mean','prob_minutes_5_below_reference','prob_minutes_5_above_reference','minutes_interval80_width','minutes_sd10')
ROLE_NAMES=('last5_minus_reference','role_cv','team_changed','role_support','last5_minus_previous5')

def fit_minutes(data,method,ridge):
    if method not in METHODS:raise ValueError('unknown_minutes_method')
    raw=data['X'];mean=raw.mean(0);scale=raw.std(0);scale[scale<1e-8]=1
    X=np.column_stack([np.ones(len(raw)),(raw-mean)/scale]);y=(data['actual']-data['last10'])/10
    penalty=np.full(X.shape[1],ridge);penalty[0]=ridge/10;coef=np.zeros(X.shape[1]);converged=False
    for iteration in range(200):
        residual=y-X@coef
        w=np.minimum(1,.5/np.maximum(abs(residual),1e-12)) if method=='huber' else np.ones(len(y))
        next_coef=np.linalg.solve(X.T@(w[:,None]*X)/len(y)+np.diag(penalty),X.T@(w*y)/len(y))
        if np.max(abs(next_coef-coef))<1e-8:coef=next_coef;converged=True;break
        coef=next_coef
    if not converged:raise ValueError('minutes_fit_not_converged')
    return {'method':method,'ridge':ridge,'mean':mean.tolist(),'scale':scale.tolist(),'coefficients':coef.tolist(),'features':FEATURES,
      'offset':'last10 earlier-appearance mean','responseScale':10,'pointBounds':[0,48],'iterations':iteration+1,'huberDeltaMinutes':5 if method=='huber' else None,
      'trainingN':len(y),'trainedThrough':max(data['date']),'status':'research only'}

def predict_minutes(model,data):
    if model['method'] in BASELINES:return np.clip(data[model['method']],0,48)
    z=(data['X']-np.array(model['mean']))/np.array(model['scale'])
    return np.clip(data['last10']+10*np.column_stack([np.ones(len(z)),z])@np.array(model['coefficients']),0,48)

class Residuals:
    """Empirical standardized errors from earlier out-of-time forecasts only."""
    def __init__(self,records=()):
        self.records=list(records);self.latest=max((r[0] for r in self.records),default=None);self.cache={}
    def add(self,day,role,error,sd):
        self.records.append((str(day),str(role),float(error)/max(3,float(sd))));self.latest=max(self.latest or str(day),str(day));self.cache={}
    def distribution(self,day,role,point,sd):
        if self.latest and self.latest>=day:raise ValueError('future_uncertainty_calibration')
        if role not in self.cache:
            own=[r[2] for r in self.records if r[1]==role]
            pool=own if len(own)>=100 else [r[2] for r in self.records]
            if len(pool)<100:raise ValueError('insufficient_calibration_errors')
            self.cache[role]=(np.quantile(pool,QGRID),np.quantile(pool,[.1,.9]),len(pool))
        qs,interval,n=self.cache[role];scale=max(3,float(sd))
        draws=np.clip(point+scale*qs,0,60);lo,hi=np.clip(point+scale*interval,0,60)
        return draws,float(lo),float(hi),n,self.latest

def minutes_features(data,draws,lower,upper,point):
    ref=data['season_blend'];delta=np.tanh((draws-ref[:,None])/10)
    uncert=np.column_stack([delta.mean(1),(delta**2).mean(1),(draws<ref[:,None]-5).mean(1),(draws>ref[:,None]+5).mean(1),(upper-lower)/10,data['X'][:,6]/10])
    point_x=np.column_stack([(point-ref)/10,np.maximum(point-ref,0)**2/100,np.maximum(ref-point,0)**2/100])
    role=np.column_stack([(data['last5']-ref)/10,data['X'][:,7],data['X'][:,11],np.minimum(data['X'][:,13],10)/10,data['X'][:,8]/10])
    return uncert,point_x,role

def probability_matrix(data,kind):
    pieces=[logit(data['p'])[:,None]];names=['baseline_logit_correction']
    if kind in ('role_only','minutes_point','minutes_uncertainty','combined'):
        pieces.append(data['roleX']);names.extend(ROLE_NAMES)
    if kind=='minutes_point':pieces.append(data['pointX']);names.extend(('point_delta','point_positive_square','point_negative_square'))
    if kind in ('minutes_uncertainty','combined'):pieces.append(data['minutesX']);names.extend(UNC_NAMES)
    if kind in ('context_refit','combined'):
        # Context column excludes its baseline-logit correction, which is already included.
        pieces.append(data['contextX']);names.extend(data['contextNames'])
    if kind not in PROB_METHODS:raise ValueError('unknown_probability_method')
    return np.column_stack(pieces),names

def fit_probability(data,kind,ridge):
    raw,names=probability_matrix(data,kind);mu=raw.mean(0);sd=raw.std(0);sd[sd<1e-8]=1
    X=np.column_stack([np.ones(len(raw)),(raw-mu)/sd]);offset=logit(data['p']);y=data['y'];coef=np.zeros(X.shape[1]);penalty=np.full(len(coef),ridge);penalty[0]=ridge/10
    def objective(b):
        eta=offset+X@b;return float(np.mean(np.logaddexp(0,eta)-y*eta)+.5*np.dot(penalty,b*b))
    for iteration in range(80):
        p=1/(1+np.exp(-np.clip(offset+X@coef,-40,40)));gradient=X.T@(p-y)/len(y)+penalty*coef
        H=X.T@((p*(1-p))[:,None]*X)/len(y)+np.diag(penalty+1e-10);step=np.linalg.solve(H,gradient);rate=1;before=objective(coef)
        while True:
            candidate=coef-rate*step;candidate[1]=max(candidate[1],-.95*sd[0])
            if objective(candidate)<=before+1e-14 or rate<1e-9:break
            rate/=2
        if np.max(abs(candidate-coef))<1e-8:coef=candidate;break
        coef=candidate
    else:raise ValueError('probability_fit_not_converged')
    return {'method':kind,'ridge':ridge,'names':names,'mean':mu.tolist(),'scale':sd.tolist(),'coefficients':coef.tolist(),'iterations':iteration+1,
      'trainingN':len(y),'trainedThrough':max(data['date']),'baseline':'fixed original Bayesian logit plus learned category-specific nonlinear corrections','status':'offline research only'}

def predict_probability(model,data):
    raw,names=probability_matrix(data,model['method'])
    if names!=model['names']:raise ValueError('probability_feature_schema_mismatch')
    z=(raw-np.asarray(model['mean']))/np.asarray(model['scale']);eta=logit(data['p'])+np.column_stack([np.ones(len(z)),z])@np.asarray(model['coefficients'])
    return 1/(1+np.exp(-np.clip(eta,-40,40)))
