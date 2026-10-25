"""Research-only joint models. No production imports or model selection hooks."""
from collections import Counter, defaultdict, OrderedDict
import itertools
import json
import math
from pathlib import Path
from statistics import NormalDist
import numpy as np

from joint_data import METRICS, independence, relationship

BASELINE_ID='independence-baseline-v1'
HISTORICAL_ID='historical-dependency-v1'
SIMULATION_ID='game-simulation-v1'
CALIBRATION_ID='calibrated-independence-v1'
FEATURE_NAMES=('legs','players','games','samePlayerFraction','teammateFraction','opponentFraction',
 'minProbability','meanProbability','probabilitySD','baselineLogit','PTS','REB','AST','FG3M',
 'meanRelativeDifficulty','difficultySD','meanEarlierMinutes','minEarlierMinutes','opportunitiesPerMinute','missingOpportunities',
 'samePlayerXLogit','teammateXLogit','opponentXLogit')


def logit(p):return math.log(max(1e-12,p)/max(1e-12,1-p))


def features(legs):
    probabilities=np.asarray([l['probability'] for l in legs]);pairs=list(itertools.combinations(legs,2))
    counts=Counter(relationship(a,b) for a,b in pairs);denominator=max(1,len(pairs))
    fractions=[counts[k]/denominator for k in ('same_player','teammates','opponents')]
    metrics=Counter(l['metric'] for l in legs);difficulty=np.asarray([l['relativeDifficulty'] for l in legs])
    minutes=[l['recentMinutes'] for l in legs];opportunities=[l.get('opportunitiesPerMinute') for l in legs]
    known=[v for v in opportunities if v is not None];base_logit=logit(independence(legs))
    values=[len(legs),len({l['playerId'] for l in legs}),len({l['gameId'] for l in legs}),*fractions,
        probabilities.min(),probabilities.mean(),probabilities.std(),base_logit,*[metrics[k] for k in METRICS],
        difficulty.mean(),difficulty.std(),np.mean(minutes),min(minutes),np.mean(known) if known else 0.,
        1-len(known)/len(legs),*[f*base_logit for f in fractions]]
    result=np.asarray(values,dtype=float)
    if not np.all(np.isfinite(result)):raise ValueError('Missing or nonfinite pregame features')
    return result


def frechet(p,legs):
    marginals=[l['probability'] for l in legs]
    return float(min(min(marginals),max(max(0.,sum(marginals)-len(marginals)+1),p)))


def fit_logistic(rows,ridge=.01,calibration_only=False):
    rows=[r for r in rows if r['outcome'] is not None]
    if len(rows)<30 or len({r['date'] for r in rows})<5:raise ValueError('Insufficient independent-date training support')
    names=('legs','baselineLogit') if calibration_only else FEATURE_NAMES
    X=np.asarray([features(r['legs']) for r in rows])[:,[FEATURE_NAMES.index(name) for name in names]]
    offset=np.asarray([logit(r['independence']) for r in rows]);y=np.asarray([r['outcome'] for r in rows])
    dates=Counter(r['date'] for r in rows);weights=np.asarray([1/dates[r['date']] for r in rows]);weights/=weights.sum()
    mean=np.sum(X*weights[:,None],axis=0);scale=np.sqrt(np.sum((X-mean)**2*weights[:,None],axis=0));scale[scale<1e-8]=1.
    X=np.column_stack([np.ones(len(X)),(X-mean)/scale]);beta=np.zeros(X.shape[1]);penalty=np.full(len(beta),ridge);penalty[0]=ridge/10
    def objective(b):
        eta=offset+X@b
        return float(np.sum(weights*(np.logaddexp(0,eta)-y*eta))+.5*np.sum(penalty*b*b))
    for iteration in range(80):
        eta=offset+X@beta;p=1/(1+np.exp(-np.clip(eta,-40,40)))
        gradient=X.T@(weights*(p-y))+penalty*beta
        hessian=X.T@((weights*p*(1-p))[:,None]*X)+np.diag(penalty+1e-10)
        step=np.linalg.solve(hessian,gradient);rate=1.;before=objective(beta)
        while rate>1e-8 and objective(beta-rate*step)>before:rate/=2
        beta-=rate*step
        if np.max(np.abs(rate*step))<1e-8:break
    return {'modelId':CALIBRATION_ID if calibration_only else HISTORICAL_ID,'featureNames':list(names),'mean':mean.tolist(),'scale':scale.tolist(),
        'coefficients':beta.tolist(),'ridge':ridge,'iterations':iteration+1,'trainingTickets':len(rows),'trainingDates':len(dates),
        'trainedThrough':max(r['date'] for r in rows),'validationStatus':'research-only; frozen before holdout'}


def logistic_predict(model,legs):
    if not model['featureNames'] or any(name not in FEATURE_NAMES for name in model['featureNames']):raise ValueError('Unsupported research feature schema')
    x=(features(legs)[[FEATURE_NAMES.index(name) for name in model['featureNames']]]-np.asarray(model['mean']))/np.asarray(model['scale'])
    eta=logit(independence(legs))+float(np.r_[1.,x]@np.asarray(model['coefficients']))
    return frechet(1/(1+math.exp(-max(-40,min(40,eta)))),legs)


def project_psd(matrix,minimum=0.):
    matrix=(matrix+matrix.T)/2
    values,vectors=np.linalg.eigh(matrix)
    return (vectors*np.maximum(minimum,values))@vectors.T


def fit_simulation(residuals,shrinkage=1.,draws=8192,seed=20261022):
    if not 0<=shrinkage<=1:raise ValueError('Invalid covariance shrinkage')
    if not residuals or len(residuals)<100 or len({r['gameId'] for r in residuals})<30:raise ValueError('Insufficient game residuals for simulation')
    Z=np.asarray([r['z'] for r in residuals]);mean=Z.mean(axis=0);scale=Z.std(axis=0);scale[scale<1e-8]=1.;Z=(Z-mean)/scale
    if Z.shape[1:]!=(4,) or not np.all(np.isfinite(Z)):raise ValueError('Invalid four-stat residuals')
    self_cov=Z.T@Z/len(Z);same=np.zeros((4,4));opposing=np.zeros((4,4));n_same=n_opposing=0
    games=defaultdict(list)
    for row,z in zip(residuals,Z):games[row['gameId']].append((row,z))
    for entries in games.values():
        for (a,za),(b,zb) in itertools.combinations(entries,2):
            cross=(np.outer(za,zb)+np.outer(zb,za))/2
            if a['team']==b['team']:same+=cross;n_same+=1
            else:opposing+=cross;n_opposing+=1
    if not n_same or not n_opposing:raise ValueError('Missing teammate or opponent residual support')
    # A PSD hierarchical covariance, rather than multiplying pairwise lifts.
    game=project_psd(opposing/n_opposing)
    team=project_psd(same/n_same-game)
    individual=project_psd(self_cov-game-team,1e-6)
    normalization=np.sqrt(np.diag(game+team+individual))
    components=[m/np.outer(normalization,normalization) for m in (individual,team,game)]
    individual=shrinkage*components[0]+(1-shrinkage)*np.eye(4)
    team=shrinkage*components[1];game=shrinkage*components[2]
    return {'modelId':SIMULATION_ID,'metrics':list(METRICS),'individual':individual.tolist(),'team':team.tolist(),'game':game.tolist(),
        'shrinkage':shrinkage,'draws':draws,'seed':seed,'residuals':len(residuals),'residualGames':len(games),
        'sameTeamPairs':n_same,'opponentPairs':n_opposing,'residualMean':mean.tolist(),'residualSD':scale.tolist(),
        'trainedThrough':max(r['date'] for r in residuals),'validationStatus':'experimental latent-performance copula; not a box-score simulator'}


class GameSimulator:
    """Shared game/team/player latent normal performance; thresholds retain p_i.

    Independent game blocks are integrated separately, using common antithetic
    Gaussian draws. No negative count statistics or impossible nested targets
    are fabricated: this simulator produces milestone outcomes only.
    """
    def __init__(self,model,draws=None,seed=None):
        if model['metrics']!=list(METRICS):raise ValueError('Unsupported simulation schema')
        self.model=model;self.draws=draws or model['draws'];self.seed=model['seed'] if seed is None else seed
        if self.draws<32 or self.draws%2:raise ValueError('Use an even number of at least 32 simulation draws')
        base=np.random.default_rng(self.seed).standard_normal((self.draws//2,8));self.base=np.vstack([base,-base]);self.cache=OrderedDict()
        self.individual=np.asarray(model['individual']);self.team=np.asarray(model['team']);self.game=np.asarray(model['game'])
    def covariance(self,legs):
        n=len(legs);cov=np.zeros((n,n))
        for i,a in enumerate(legs):
            x=METRICS.index(a['metric'])
            for j,b in enumerate(legs):
                if a['gameId']!=b['gameId']:continue
                y=METRICS.index(b['metric']);value=self.game[x,y]
                if a['team']==b['team']:value+=self.team[x,y]
                if a['playerId']==b['playerId']:value+=self.individual[x,y]
                cov[i,j]=value
        return cov
    def predict(self,legs):
        result=1.
        groups=defaultdict(list)
        for leg in legs:groups[leg['gameId']].append(leg)
        for group in groups.values():
            if len(group)==1:result*=group[0]['probability'];continue
            cov=self.covariance(group)
            if np.max(np.abs(cov-np.eye(len(group))))<1e-12:result*=independence(group);continue
            key=cov.round(12).tobytes()
            if key in self.cache:Z=self.cache.pop(key);self.cache[key]=Z
            else:
                # Fixed-order Cholesky gives reproducible common random numbers.
                root=np.linalg.cholesky(cov+1e-12*np.eye(len(group)))
                Z=self.base[:,:len(group)]@root.T;self.cache[key]=Z
                if len(self.cache)>128:self.cache.popitem(last=False)
            cut=np.asarray([NormalDist().inv_cdf(1-l['probability']) for l in group])
            count=np.all(Z>cut,axis=1).sum()
            result*=float((count+.5)/(self.draws+1))
        return frechet(result,legs)


def estimate_joint_probability(legs,context=None):
    """Explicit, research-only counterpart of the production JS interface."""
    context=context or {};model=context.get('model');identifier=model['modelId'] if model else BASELINE_ID
    if identifier==BASELINE_ID:p=independence(legs)
    elif identifier in (HISTORICAL_ID,CALIBRATION_ID):p=logistic_predict(model,legs)
    elif identifier==SIMULATION_ID:p=GameSimulator(model).predict(legs)
    else:raise ValueError('Unknown research model')
    return {'probability':p,'individualProbabilities':[l['probability'] for l in legs],'modelId':identifier,
        'validationStatus':'research-only; not enabled in production',
        'assumptions':['Conditional on every selected player appearing.','Uses strictly earlier individual history.',
            'Games are independent latent blocks.' if identifier==SIMULATION_ID else 'Frozen model; no live calibration.'],
        'warnings':['Hypothetical contracts without historical odds: profitability is not established.',
            'Availability, historical injury reports and starting lineups are unavailable.']}


def save_model(path,model):Path(path).write_text(json.dumps(model,sort_keys=True,indent=2,allow_nan=False)+'\n')
def load_model(path):
    model=json.loads(Path(path).read_text())
    if model.get('modelId') not in (BASELINE_ID,HISTORICAL_ID,SIMULATION_ID,CALIBRATION_ID):raise ValueError('Unknown model artifact')
    return model
