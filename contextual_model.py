"""Regularized, monotone milestone corrections; offline research only."""
import numpy as np
from contextual_data import FEATURE_NAMES,OPPONENT_COLUMNS,GAME_COLUMNS
FAMILIES=('calibration','schedule_ridge','opponent_ridge','context_offset','context_ridge','context_nonlinear')
RIDGES=(.001,.01,.1)
MODEL_ID='contextual-milestones-v1'

def logit(p):
    p=np.clip(p,1e-9,1-1e-9);return np.log(p)-np.log1p(-p)

def matrix(data,family):
    if family not in FAMILIES:raise ValueError('unknown_family')
    p=np.asarray(data['p']);x=np.asarray(data['X']);cols=[];names=[]
    if family!='context_offset':cols.append(logit(p));names.append('baseline_logit_correction')
    indices=() if family=='calibration' else GAME_COLUMNS if family=='schedule_ridge' else OPPONENT_COLUMNS if family=='opponent_ridge' else range(len(FEATURE_NAMES))
    for i in indices:cols.append(x[:,i]);names.append(FEATURE_NAMES[i])
    if family=='context_nonlinear':
        for i in range(8):cols.append(x[:,i]**2);names.append(FEATURE_NAMES[i]+'__squared')
        for i in range(7):cols.append(x[:,i]*x[:,12]);names.append(FEATURE_NAMES[i]+'__home')
    return np.column_stack(cols),names

def fit(data,family,ridge):
    raw,names=matrix(data,family);y=np.asarray(data['y'],float);n=len(y)
    if n<100 or not np.isfinite(raw).all() or np.any((y!=0)&(y!=1)):raise ValueError('invalid_training_sample')
    mean=raw.mean(axis=0);scale=raw.std(axis=0);scale[scale<1e-8]=1
    design=np.column_stack([np.ones(n),(raw-mean)/scale]);offset=logit(data['p'])
    beta=np.zeros(design.shape[1]);penalty=np.full(len(beta),ridge);penalty[0]=ridge/10
    # Offset retains the original posterior exactly when coefficients are zero.
    # A positive final baseline slope guarantees ordered milestone probabilities.
    def project(b):
        b=b.copy()
        if 'baseline_logit_correction' in names:b[1]=max(b[1],-.95*scale[0])
        return b
    def objective(b):
        eta=offset+design@b
        return float(np.mean(np.logaddexp(0,eta)-y*eta)+.5*np.sum(penalty*b*b))
    converged=False
    for iteration in range(80):
        eta=offset+design@beta;p=1/(1+np.exp(-np.clip(eta,-40,40)))
        gradient=design.T@(p-y)/n+penalty*beta
        hessian=design.T@((p*(1-p))[:,None]*design)/n+np.diag(penalty+1e-10)
        step=np.linalg.solve(hessian,gradient);rate=1.;before=objective(beta)
        candidate=project(beta-step)
        while rate>1e-9 and objective(candidate)>before+1e-14:
            rate/=2;candidate=project(beta-rate*step)
        change=float(np.max(np.abs(candidate-beta)));beta=candidate
        if change<1e-8:converged=True;break
    return {'modelId':MODEL_ID,'family':family,'ridge':ridge,'names':names,'mean':mean.tolist(),'scale':scale.tolist(),
            'coefficients':beta.tolist(),'iterations':iteration+1,'converged':converged,'objective':objective(beta),'trainingRows':n,
            'baseline':'unaltered season-blend-v1 posterior; fixed logit offset plus regularized corrections',
            'minimumBaselineLogitSlope':.05,'status':'offline research only; no activation'}

def predict(model,data):
    raw,names=matrix(data,model['family'])
    if names!=model['names']:raise ValueError('feature_schema_mismatch')
    mean=np.asarray(model['mean']);scale=np.asarray(model['scale']);beta=np.asarray(model['coefficients'])
    if np.any(scale<=0) or not np.isfinite(np.r_[mean,scale,beta]).all():raise ValueError('invalid_model_parameters')
    z=(raw-mean)/scale
    eta=logit(data['p'])+np.column_stack([np.ones(len(z)),z])@beta
    return 1/(1+np.exp(-np.clip(eta,-40,40)))
