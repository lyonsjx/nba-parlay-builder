"""Read-only replay of frozen predictions and chronological Bayesian fixtures."""
from pathlib import Path
import csv,gzip,hashlib,json,math,sys
ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from joint_models import logistic_predict
from joint_data import independence
from expanded_model import load,predict
from shadow_pilot import ProspectiveModels,HASHES,POLICY_HASH,sha
from shadow_forecasts import contract
from test_shadow_pilot import fixture

def sample(path,step):
 with gzip.open(path,'rt') as stream:
  for i,line in enumerate(stream):
   if i%step==0:yield json.loads(line)
models=ProspectiveModels();assert not models.errors,models.errors
original=models.original.model;expanded=models.expanded
joint=[]
for row in sample(ROOT/'reports/joint-probability-2025-26/holdout-predictions.jsonl.gz',73):
 p=logistic_predict(original,row['legs']);old=row['predictions']['historical-dependency-v1'];assert abs(p-old)<1e-12,(p,old)
 assert abs(independence(row['legs'])-row['independence'])<1e-12
 joint.append({'id':row['id'],'probability':p})
with (ROOT/'reports/joint-probability-expanded/scores.csv').open() as stream:scores={r['ticketId']:r for r in csv.DictReader(stream)}
expanded_rows=[]
for row in sample(ROOT/'reports/joint-probability-expanded/tickets-2025-26.jsonl.gz',251):
 if row['id'] not in scores:continue
 p=predict(expanded,row['legs'])['probability'];old=float(scores[row['id']]['historical-dependency-expanded-v1']);assert p is not None and abs(p-old)<1e-12,(row['id'],p,old)
 expanded_rows.append({'id':row['id'],'probability':p})
cases=[]
for kind in ('original','expanded','outside'):
 for n in (6,7):
  rows,ctx=fixture(kind,n);legs=[{**l,'key':contract(l)} for l in rows];a=math.prod(l['recommendation']['estimatedHit']/100 for l in rows);result=models.predictions(legs,ctx,a)
  assert result['H']['selectedKey']=={'original':'B','expanded':'C','outside':'A'}[kind]
  cases.append({'kind':kind,'size':n,'individual':[l['recommendation'] for l in rows],'models':{k:{'probability':v['probability'],'status':v['status'],'support':v['support']} for k,v in result.items()}})
reference=ROOT/'reports/hoxbox-migration/mac-model-reference.json'
result={'status':'VERIFIED','models':HASHES,'hybridPolicy':POLICY_HASH,'jointSample':len(joint),'expandedSample':len(expanded_rows),'maximumAbsoluteTolerance':1e-12,'cases':cases,'fullHistoricalRuns':'DEFERRED: migration window; sampled frozen holdout replay executed without fitting.'}
if '--reference' in sys.argv:reference.write_text(json.dumps(result,indent=2)+'\n');print('Mac model reference saved',len(joint),len(expanded_rows))
else:
 ref=json.loads(reference.read_text());assert ref['models']==result['models']
 differences=[]
 def equal(a,b):
  if isinstance(a,dict):
   assert set(a)==set(b)
   for k in a:equal(a[k],b[k])
  elif isinstance(a,list):
   assert len(a)==len(b)
   for x,y in zip(a,b):equal(x,y)
  elif isinstance(a,float) and isinstance(b,(float,int)):
   differences.append(abs(a-b));assert abs(a-b)<1e-12,(a,b)
  else:assert a==b,(a,b)
 for a,b in zip(ref['cases'],cases):
  equal(a['individual'],b['individual'])
  for k in a['models']:
   x,y=a['models'][k],b['models'][k];assert x['status']==y['status'] and x['support']==y['support']
   assert x['probability']==y['probability'] or abs(x['probability']-y['probability'])<1e-12
 result['macBayesianFixturesMatch']=True;result['macBayesianMaximumAbsoluteDifference']=max(differences,default=0);result['macFourModelFixturesMatch']=True
 (ROOT/'reports/hoxbox-migration/linux-model-verification.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items() if k!='cases'}))
