"""Paired proper scores on identical rows with conservative overlap uncertainty."""
from datetime import date
import numpy as np
from challenger_data import POLICY,primary,take,evidence,digest
from joint_evaluation import score,paired_interval

def logloss(p,y):
 p=np.clip(p,1e-12,1-1e-12);return -(y*np.log(p)+(1-y)*np.log1p(-p))
def components(rows):
 parent={};seen={};labels=[];epoch=date(1970,1,5)
 def find(x):
  parent.setdefault(x,x)
  while parent[x]!=x:parent[x]=parent[parent[x]];x=parent[x]
  return x
 def union(a,b):
  a,b=find(a),find(b)
  if a!=b:parent[max(a,b)]=min(a,b)
 for r in rows:
  bucket=(date.fromisoformat(r['date'])-epoch).days//14;find(bucket);labels.append(bucket)
  tokens=[('date',r['date'])]+[('game',g) for g in r['games']]+[('player',p) for p in r['players']]
  for token in tokens:
   if token in seen:union(bucket,seen[token])
   seen[token]=bucket
 return np.array([find(b) for b in labels])
def grouped_interval(values,labels):
 keys,index=np.unique(labels,return_inverse=True);out={'difference':float(np.mean(values)) if len(values) else None,'lower':None,'upper':None,'components':len(keys),'minimumComponents':6,'seed':POLICY['seed'],'repetitions':POLICY['bootstrapRepetitions'],'method':'paired two-week calendar blocks unioned transitively by shared players, games and dates'}
 if len(keys)<6 or len(values)<30:return {**out,'status':'insufficient overlap components; interval withheld'}
 sums=np.bincount(index,weights=values);counts=np.bincount(index);rng=np.random.default_rng(POLICY['seed']);draws=rng.integers(0,len(keys),(POLICY['bootstrapRepetitions'],len(keys)));estimates=sums[draws].sum(1)/counts[draws].sum(1)
 return {**out,'lower':float(np.quantile(estimates,.025)),'upper':float(np.quantile(estimates,.975)),'status':'descriptive grouped interval; not an approval'}

def comparison(d,p,labels):
 y=d['y'];base=d['p'];brier=(p-y)**2-(base-y)**2;loss=logloss(p,y)-logloss(base,y)
 return {'n':len(y),'identicalCohortSha256':digest(sorted(d['ids'].tolist())),'baseline':score(base,y),'candidate':score(p,y),
 'brierDifference':grouped_interval(brier,labels),'logLossDifference':grouped_interval(loss,labels),
 'temporalSensitivities':{f'{w}Week':{'brier':paired_interval(d['date'].tolist(),brier,repetitions=POLICY['bootstrapRepetitions'],block_weeks=w,seed=POLICY['seed']),
 'logLoss':paired_interval(d['date'].tolist(),loss,repetitions=POLICY['bootstrapRepetitions'],block_weeks=w,seed=POLICY['seed'])} for w in (2,4)},
 'direction':'candidate minus frozen baseline; negative is lower loss',
 'uncertaintyLimit':'Temporal sensitivities do not fully retain cross-date shared-player dependence; frozen fits, selection uncertainty and multiplicity are not covered.'}

def evaluate(d,p):
 if p.shape!=d['p'].shape or not np.isfinite(p).all() or np.any((p<0)|(p>1)):raise ValueError('Unpaired or invalid prediction cohort')
 labels=components(d['rows']);main=primary(d)
 result={'overall':comparison(d,p,labels),'primary':comparison(take(d,main),p[main],labels[main]),'primaryDefinition':'baseline [70%,90%)' if d['family']=='individual' else 'same-game six/seven-leg tickets',
 'primaryEvidence':evidence(take(d,main),'shadow'),'probabilityRanges':{},'baselineId':'season-blend-v1' if d['family']=='individual' else 'independence-baseline-v1'}
 for lo,hi in ((0,.5),(.5,.7),(.7,.8),(.8,.9),(.9,1.0000001)):
  mask=(d['p']>=lo)&(d['p']<hi);result['probabilityRanges'][f'{lo:.1f}–{min(hi,1):.1f}']={'n':int(mask.sum()),'baseline':score(d['p'][mask],d['y'][mask]),'candidate':score(p[mask],d['y'][mask])}
 return result

def shadow_gate(evaluations):
 reasons=[]
 for period,e in evaluations.items():
  if not e['primaryEvidence']['eligible']:reasons.append(period+': insufficient primary sample '+', '.join(e['primaryEvidence']['gaps']))
  c=e['primary'];b=c['brierDifference'];l=c['logLossDifference'];rule=POLICY['shadowImprovement']
  if b['upper'] is None:reasons.append(period+': grouped Brier uncertainty unavailable')
  elif b['upper']>=-rule['minimumBrierGain']:reasons.append(period+': grouped Brier gain below declared standard')
  if l['upper'] is None or l['upper']>rule['maxLogLossIncrease']:reasons.append(period+': no grouped non-worsening log-loss evidence')
  if c['candidate']['ece'] is None or c['candidate']['ece']-c['baseline']['ece']>rule['maxEceIncrease']:reasons.append(period+': calibration gate failed')
 return {'recommendedForShadowReview':not reasons,'reasons':reasons,'approvalGranted':False,'activeShadowAdded':False,'productionPromoted':False,
 'note':'Minimum floors are conservative evidence policies, not power guarantees. Even a passing result requires human review, a new prospective protocol and separate explicit approval; historical reuse remains a limitation.'}
