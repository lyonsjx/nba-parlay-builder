"""Versioned pregame marginal challenger. No production estimate is changed."""
from pathlib import Path
import hashlib,json,math
from recommendations import _completed_games,posterior_parameters,role_context
MODEL_ID='minutes-role-offset-v1';METRICS=('PTS','REB','AST','FG3M')
FEATURES=('baseline_logit',*METRICS,'log_minutes_ratio','minutes_cv','role_support','log_rate_trend','current_weight','team_changed','log_recent_minutes_trend')
ROOT=Path(__file__).resolve().parent

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def clip(v,a,b):return max(a,min(b,v))
def context(current,prior,team,metric):
    history=current+prior
    if metric not in METRICS or len(history)<10:return {'available':False,'reason':'insufficient_earlier_history'}
    if any(not isinstance(g.get('MIN'),(int,float)) or not math.isfinite(g['MIN']) or g['MIN']<=0 for g in history):return {'available':False,'reason':'invalid_earlier_minutes'}
    recent=[]
    for g in history:
        if g['team']!=team:break
        recent.append(g)
        if len(recent)==10:break
    if len(recent)<3:return {'available':False,'reason':'fewer_than_three_current_team_appearances'}
    role=role_context(current,prior,team);_,_,strength=posterior_parameters(0,len(current),0,len(prior),role['roleChanged'])
    wprior=strength/len(prior) if prior else 0
    minutes=sum(g['MIN'] for g in current)+wprior*sum(g['MIN'] for g in prior)
    exposure=len(current)+strength
    if not minutes or not exposure:return {'available':False,'reason':'reference_minutes_unavailable'}
    ref=minutes/exposure;stat=sum(g[metric] for g in current)+wprior*sum(g[metric] for g in prior)
    weights=[.85**i for i in range(len(recent))];weight=sum(weights);projected=sum(w*g['MIN'] for w,g in zip(weights,recent))/weight
    variance=sum(w*(g['MIN']-projected)**2 for w,g in zip(weights,recent))/weight
    recent_rate=(sum(w*g[metric] for w,g in zip(weights,recent))+.5)/(sum(w*g['MIN'] for w,g in zip(weights,recent))+1)
    reference_rate=(stat+.5)/(minutes+1)
    five=sum(g['MIN'] for g in recent[:5])/len(recent[:5]);ten=sum(g['MIN'] for g in recent)/len(recent)
    values=[clip(math.log(projected/ref),-1.5,1.5),clip(math.sqrt(variance)/projected,0,1.5),len(recent)/10,
            clip(math.log(recent_rate/reference_rate),-2,2),len(current)/(len(current)+20),float(role['teamChanged'] or role['currentTeamChanged']),clip(math.log(five/ten),-1,1)]
    return {'available':True,'values':values,'projectedMinutes':projected,'minutesSD':math.sqrt(variance),'referenceMinutes':ref,'roleAppearances':len(recent),'historyAppearances':len(history),'roleChanged':role['roleChanged'],'conditionalOnAppearance':True}
def vector(probability,metric,ctx):
    p=clip(probability,1e-6,1-1e-6)
    return [math.log(p/(1-p)),*[float(m==metric) for m in METRICS],*ctx['values']]
def prediction(model,probability,metric,ctx):
    if not ctx.get('available'):return {'modelId':MODEL_ID,'status':'unavailable','probability':None,'reason':ctx.get('reason'),'context':ctx}
    x=vector(probability,metric,ctx);z=sum(b*(v-m)/s for b,v,m,s in zip(model['coefficients'],x,model['means'],model['scales']))
    p=1/(1+math.exp(-clip(z,-35,35)))
    return {'modelId':MODEL_ID,'status':'available','probability':p,'context':ctx,'featureVector':x}
class MinutesChallenger:
    def __init__(self,path=None,manifest=None):
        path=Path(path or ROOT/'models/minutes-role-v1.json');manifest=Path(manifest or ROOT/'models/minutes-role-v1-manifest.json')
        m=json.loads(manifest.read_text());assert sha(path)==m['artifactSha256'],'Challenger artifact hash mismatch'
        self.model=json.loads(path.read_text());self.hash=m['artifactSha256']
        if self.model['modelId']!=MODEL_ID or self.model['features']!=list(FEATURES) or self.model['productionActive'] is not False:raise ValueError('Unexpected challenger schema or activation')
        if not .1<=self.model['coefficients'][0]<=3 or self.model['means'][0]!=0 or self.model['scales'][0]!=1:raise ValueError('Invalid monotonic calibration slope')
        if self.model['sourceSha256']!=sha(__file__):raise ValueError('Challenger feature implementation changed after freeze')
    def predict(self,leg,current,prior,day):
        if current is None or prior is None:return {'modelId':MODEL_ID,'status':'unavailable','probability':None,'reason':'history_unavailable'}
        cur=_completed_games(current['games'],day);old=_completed_games(prior['games'],day,[g['id'] for g in cur])
        result=prediction(self.model,leg['recommendation']['estimatedHit']/100,leg['metric'],context(cur,old,leg['team'],leg['metric']))
        return {**result,'artifactSha256':self.hash}
