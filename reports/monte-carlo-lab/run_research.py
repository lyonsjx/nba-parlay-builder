"""Bounded chronological research on Black-Box, offline archives only."""
from pathlib import Path
import sys,json,time,hashlib,gzip,platform
from collections import defaultdict
import numpy as np
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));OUT=Path(__file__).resolve().parent
from backtest import load_season,TARGETS
from game_lab_research import *
from joint_data import schedule_from_logs
from joint_evaluation import score,paired_interval
from challenger_evaluation import components,grouped_interval
def count_cdf(grid,mu,var=None):
    if var is not None and var>mu and mu>0:
        size=mu*mu/(var-mu);prob=mu/var
        pmf=np.exp(np.array([math.lgamma(k+size)-math.lgamma(size)-math.lgamma(k+1)+size*math.log(prob)+k*math.log1p(-prob) for k in grid]))
    else:pmf=np.exp(np.array([-mu+k*math.log(mu)-math.lgamma(k+1) for k in grid]))
    return np.minimum(1,np.cumsum(pmf))
CLOCK=time.monotonic();logs={};inputs={}
for season in ('2023-24','2024-25','2025-26'):
 p=ROOT/'data/backtests'/f'nba_{season}_Regular_Season.json.gz';assert p.exists(),'Offline archive required; never fetch'
 logs[season],inputs[season]=load_season(season)
print('Building strictly lagged residuals',flush=True);R=residuals(logs['2024-25'],logs['2023-24']);print('Residuals',len(R),flush=True)
METRICS=('PTS','REB','AST','FG3M')
def cases(season,prior,after='0000',before='9999'):
 fixtures=schedule_from_logs(season);actual={(g['id'],p):g for p,gs in season.items() for g in gs};out=[]
 for fixture in fixtures[::20]:
  if not after<fixture['date']<=before:continue
  day=fixture['date'];players=[]
  # Player eligibility based on earlier known team, never final participation.
  for pid in sorted(set(season)|set(prior)):
   cur=[g for g in season.get(pid,[]) if g['date']<day];pr=prior.get(pid,[]);past=sorted(cur+pr,key=lambda g:(g['date'],g['id']),reverse=True)
   if not past or past[0]['team'] not in fixture['teams']:continue
   if ( __import__('datetime').date.fromisoformat(day)-__import__('datetime').date.fromisoformat(past[0]['date'])).days>240:continue
   try:rows,w,meta=history(cur,pr,day,past[0]['team'])
   except ValueError:continue
   if np.dot(w,[g['MIN'] for g in rows])<20:continue
   players.append({'id':pid,'team':past[0]['team'],'games':rows,'weights':w.tolist(),'meta':meta})
  players=sorted(players,key=lambda p:(-sum(g['MIN']*w for g,w in zip(p['games'],p['weights'])),p['id']))[:8]
  if len(players)<6:continue
  legs=[]
  for metric in METRICS:
   for p in players:
    cur=p['games'][:p['meta']['currentN']];pr=p['games'][p['meta']['currentN']:];s=p['meta']['priorStrength'];n=len(cur)
    choices=[]
    for threshold in TARGETS[metric]:
     a,b,_=posterior_parameters(sum(g[metric]>=threshold for g in cur),n,sum(g[metric]>=threshold for g in pr),len(pr),p['meta']['roleChanged']);prob=a/(a+b);choices.append((abs(prob-.8),threshold,prob))
    _,threshold,prob=min(choices);legs.append({'playerId':p['id'],'gameId':fixture['id'],'team':p['team'],'metric':metric,'threshold':threshold,'probability':prob})
  # Label lookup happens only after roster proxy and thresholds are fixed.
  out.append({'date':day,'game':fixture['id'],'players':players,'legs':legs,'actual':{p['id']:actual.get((fixture['id'],p['id'])) for p in players}})
 return out

def evaluate(model,cases,n,full=False):
 rows=[];tickets=[];dist=[];mins=[];viol=0
 for idx,c in enumerate(cases):
  draws=simulate(model,c['players'],n,1701+idx)
  hits=[];ys=[];ps=[];base=[]
  for leg in c['legs']:
   a=c['actual'][leg['playerId']]
   if not a or not valid(a):continue
   sim=draws[leg['playerId']][leg['metric']];p=float(np.mean(sim>=leg['threshold']));y=int(a[leg['metric']]>=leg['threshold'])
   rows.append({'date':c['date'],'players':[leg['playerId']],'games':[c['game']],'metric':leg['metric'],'p':p,'baseline':leg['probability'],'y':y});hits.append(sim>=leg['threshold']);ys.append(y);ps.append(p);base.append(leg['probability'])
  # Exactly the six preselected contracts. Missing one makes ticket ungradable.
  selected=c['legs'][:6]
  if all(c['actual'][l['playerId']] and valid(c['actual'][l['playerId']]) for l in selected):
   h=np.array([draws[l['playerId']][l['metric']]>=l['threshold'] for l in selected]);y=int(all(c['actual'][l['playerId']][l['metric']]>=l['threshold'] for l in selected));tickets.append({'date':c['date'],'players':sorted({l['playerId'] for l in selected}),'games':[c['game']],'p':float(h.all(0).mean()),'baseline':float(np.prod([l['probability'] for l in selected])),'y':y})
  if full:
   for p in c['players']:
    a=c['actual'][p['id']]
    if not a or not valid(a):continue
    d=draws[p['id']];viol+=int(np.any(d['PTS']<3*d['FG3M']))
    m=d['MIN'];lo,hi=np.quantile(m,[.1,.9]);mins.append({'date':c['date'],'prediction':float(m.mean()),'actual':a['MIN'],'covered':bool(lo<=a['MIN']<=hi)})
    for metric in METRICS:
     observed=a[metric];x=np.sort(d[metric]);crps=float(np.abs(x-observed).mean()-np.dot(2*np.arange(1,n+1)-n-1,x)/n**2)
     vals=np.array([g[metric] for g in p['games']]);w=np.array(p['weights']);mu=float(w@vals);var=float(w@((vals-mu)**2));grid=np.arange(int(max(vals.max(),observed)+80));target=(grid>=observed)
     po=float(np.sum((count_cdf(grid,max(mu,1e-6))-target)**2))
     nb=float(np.sum((count_cdf(grid,mu,var)-target)**2)) if var>mu and mu>0 else po
     dist.append({'metric':metric,'copulaCRPS':crps,'poissonCRPS':po,'negativeBinomialCRPS':nb,'overdispersed':var>mu,'outsideEarlierSupport':observed>vals.max()})
 def summary(rs):
  if not rs:return {'n':0}
  p=np.array([r['p'] for r in rs]);b=np.array([r['baseline'] for r in rs]);y=np.array([r['y'] for r in rs]);dates=[r['date'] for r in rs]
  clip=lambda a:np.clip(a,1e-6,1-1e-6)
  loss=lambda a:-(y*np.log(clip(a))+(1-y)*np.log1p(-clip(a)))
  return {'overlapCompleteBrierInterval':grouped_interval((p-y)**2-(b-y)**2,components(rs)),'overlapCompleteLogLossInterval':grouped_interval(loss(p)-loss(b),components(rs)),'lab':score(p,y),'bayesianReference':score(b,y),'pairedBrierDifference':paired_interval(dates,(p-y)**2-(b-y)**2,repetitions=500),'pairedLogLossDifference':paired_interval(dates,loss(p)-loss(b),repetitions=500),'probabilityRange70to90':{'n':int(sum(.7<=r['baseline']<=.9 for r in rs)),'lab':score([r['p'] for r in rs if .7<=r['baseline']<=.9],[r['y'] for r in rs if .7<=r['baseline']<=.9]),'bayesian':score([r['baseline'] for r in rs if .7<=r['baseline']<=.9],[r['y'] for r in rs if .7<=r['baseline']<=.9])}}
 result={'categories':{m:summary([r for r in rows if r['metric']==m]) for m in METRICS},'jointSixLegs':summary(tickets),'games':len(cases),'scoredContracts':len(rows),'scoredTickets':len(tickets),'countConsistencyViolations':viol}
 if full:
  result['distributionFit']={m:{k:float(np.mean([r[k] for r in dist if r['metric']==m])) for k in ('copulaCRPS','poissonCRPS','negativeBinomialCRPS','overdispersed','outsideEarlierSupport')} for m in METRICS}
  result['minutes']={'n':len(mins),'MAE':float(np.mean([abs(r['prediction']-r['actual']) for r in mins])),'RMSE':float(np.sqrt(np.mean([(r['prediction']-r['actual'])**2 for r in mins]))),'interval80Coverage':float(np.mean([r['covered'] for r in mins]))}
 return result

devcases=cases(logs['2024-25'],logs['2023-24'],after='2025-01-15');training=[r for r in R if r['date']<='2025-01-15'];development={}
for shrink in (.25,.5,1.):
 model=fit(training,shrink);print('Development',shrink,len(devcases),flush=True);development[str(shrink)]=evaluate(model,devcases,1000)
criterion=lambda k:float(np.mean([v['lab']['brier'] for v in development[k]['categories'].values()]))+development[k]['jointSixLegs']['lab']['brier']
selected=min(development,key=criterion);model=fit(R,float(selected));model.update(inputs=inputs,selection={'period':'2024-25 after 2025-01-15','criterion':'equal category Brier mean + six-leg Brier','selectedShrinkage':float(selected)},frozenBeforeEvaluation=True,sourceHashes={f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in ('game_lab_research.py','game_lab_data.py','joint_models.py','recommendations.py')})
path=ROOT/'web/game-lab-model-v1.json';path.write_text(json.dumps(model,sort_keys=True,indent=2)+'\n');print('Frozen',selected,'evaluating 2025-26',flush=True)
holdout=cases(logs['2025-26'],logs['2024-25']);evaluation=evaluate(model,holdout,5000,True)
result={'version':VERSION,'inputs':inputs,'protocolSha256':hashlib.sha256((OUT/'protocol.md').read_bytes()).hexdigest(),'modelSha256':hashlib.sha256(path.read_bytes()).hexdigest(),'development':development,'selectedShrinkage':selected,'evaluation':evaluation,'evaluationWarning':'2025-26 has already been inspected during earlier research; this is retrospective validation, not an untouched prospective test. No 2026-27 outcomes used.','archivedForecastCoverage':'Full exact-cutoff distribution inputs were not durably archived for old forecasts; separate archive audit reports comparisons without claiming historical input-vintage reproduction.','wallSeconds':time.monotonic()-CLOCK,'machine':platform.node(),'productionChanged':False,'shadowChanged':False,'probabilityClipping':'Log-loss paired intervals use 1e-6 numerical floor; raw score table uses inherited 1e-12 floor. Empirical zero tails can be overconfident.'}
(OUT/'validation.json').write_text(json.dumps(result,indent=2)+'\n')
public={'version':VERSION,'modelSha256':result['modelSha256'],'evaluationWarning':result['evaluationWarning'],'evaluation':evaluation,'productionChanged':False,'shadowChanged':False,'conclusion':'No accuracy advantage established. Retrospective evaluation; small, dependent samples, especially complete tickets. Empirical tails and availability conditioning limit inference.'};(ROOT/'web/game-lab-validation.json').write_text(json.dumps(public,indent=2)+'\n')
# A real historical pregame fixture for browser/engine checks; no target outcomes.
c=holdout[-1];
from nba_api.stats.static import players as nba_players
name_map={str(p['id']):p['full_name'] for p in nba_players.get_players()}
for p in c['players']:p['name']=name_map.get(p['id'],p['id'])
fixture={'version':VERSION,'game':{'id':c['game'],'date':c['date'],'away':{'abbreviation':sorted({p['team'] for p in c['players']})[0]},'home':{'abbreviation':sorted({p['team'] for p in c['players']})[-1]}},'cutoff':c['date'],'players':c['players'],'legs':c['legs'][:6],'model':model}
(OUT/'fixture.json').write_text(json.dumps(fixture,indent=2)+'\n');print('Completed',result['wallSeconds'],evaluation['scoredContracts'],'contracts',flush=True)
