"""Versioned offline challenger CLI. Has no production or shadow activation path."""
from pathlib import Path
from datetime import datetime,timezone
import argparse,json,platform,re,sys
import numpy as np
from challenger_data import ROOT,POLICY,METRICS,validate_policy,sources,verify_sources,sha,digest,encode,individual,joint,period,primary,take,evidence
from challenger_models import fit,predict
from challenger_evaluation import evaluate,shadow_gate
OUT=ROOT/'reports/model-challengers'
CODE=('challenger_data.py','challenger_models.py','challenger_evaluation.py','challenger_pipeline.py','challenger_runner.py')
def write_new(path,data):
 path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('x') as stream:stream.write(json.dumps(data,sort_keys=True,indent=2,allow_nan=False)+'\n')
def code_hashes():return {p:sha(ROOT/p) for p in CODE}
def stamp():return datetime.now(timezone.utc).isoformat()
def groups():return [(m,'individual') for m in METRICS]+[('SGP','joint')]
def dataset(group,season):return joint(season) if group=='SGP' else individual(season,group)
def plan_check(plan):
 validate_policy(plan['policy'])
 if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}',plan['version']):raise ValueError('Invalid explicit study version')
 if plan['codeHashes']!=code_hashes():raise ValueError('Challenger source changed; create a new version')
 verify_sources(plan['inputAndFrozenHashes'])
def load_plan(path):
 path=Path(path);plan=json.loads(path.read_text())
 if path.with_suffix('.sha256').read_text().strip()!=sha(path):raise ValueError('Plan integrity failure')
 plan_check(plan);return plan

def prepare(version):
 if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}',version):raise ValueError('Use an explicit safe version')
 validate_policy(POLICY);inputs=sources();coverage={}
 for g,_ in groups():
  d=dataset(g,'2024-25');coverage[g]={}
  for stage,bounds in [('training',POLICY['train']),('selection',POLICY['selection']),('evaluation',POLICY['evaluation'])]:
   part=period(d,bounds);scope=part if stage=='training' else take(part,primary(part));coverage[g][stage]=evidence(scope,stage if stage in ('training','selection') else 'shadow')
  coverage[g]['sourceRows']=len(d['y']);coverage[g]['quality']=d.get('quality',{});coverage[g]['features']=d['featureNames']
 plan={'schemaVersion':1,'version':version,'createdAt':stamp(),'policy':POLICY,'inputAndFrozenHashes':inputs,'codeHashes':code_hashes(),'coverage':coverage,
 'baselines':['season-blend-v1','independence-baseline-v1'],'noCurrentProspectiveDataRead':True,'trainingEnabled':any(v['training']['eligible'] and v['selection']['eligible'] for v in coverage.values()),
 'warning':POLICY['warning'],'resources':{'threads':1,'cpuSeconds':180,'wallSeconds':600,'linuxAddressSpaceGiB':2,'hoxboxCpuQuotaPercent':25,'hoxboxMemoryMaxGiB':1,'hoxboxNice':19}}
 path=OUT/'plans'/f'{version}.json';write_new(path,plan)
 with path.with_suffix('.sha256').open('x') as stream:stream.write(sha(path)+'\n')
 return {'plan':str(path),'sha256':sha(path),'trainingEnabled':plan['trainingEnabled'],'coverage':coverage}

def run(path):
 plan=load_plan(path);key=digest(plan);folder=OUT/'runs'/f"{plan['version']}-{key[:12]}";folder.parent.mkdir(parents=True,exist_ok=True);folder.mkdir() # Exclusive: never retrain/overwrite a run.
 write_new(folder/'plan.json',plan);events=[{'event':'verified-plan','at':stamp()}];trained={};readiness={}
 for g,kind in groups():
  cover=plan['coverage'][g]
  if not cover['training']['eligible'] or not cover['selection']['eligible']:
   readiness[g]={'status':'training-deferred-insufficient-data','coverage':cover};continue
  d=dataset(g,'2024-25');train=period(d,POLICY['train']);valid=period(d,POLICY['selection']);mask=primary(valid);scores=[]
  if not evidence(train,'training')['eligible'] or not evidence(take(valid,mask),'selection')['eligible']:raise ValueError('Current verified data does not meet the frozen training/selection floors')
  if not len(valid['y'][mask]):raise ValueError('No identical primary validation cohort')
  for family in POLICY['families']:
   for ridge in POLICY['ridges']:
    model=fit(train,family,ridge);p=predict(model,valid)
    scores.append({'family':family,'ridge':ridge,'primaryBrier':float(np.mean((p[mask]-valid['y'][mask])**2)),'primaryLogLoss':float(np.mean(__import__('challenger_evaluation').logloss(p[mask],valid['y'][mask])))})
  best=min(scores,key=lambda r:(r['primaryBrier'],r['primaryLogLoss'],POLICY['families'].index(r['family']),-r['ridge']))
  final=take(d,d['date']<=POLICY['selection'][1]);model=fit(final,best['family'],best['ridge']);model.update(kind=kind,group=g,trainedFrom=str(min(final['date'])),trainedThrough=str(max(final['date'])))
  trained[g]={'model':model,'selectionScores':scores,'selected':best,'trainingCohortSha256':digest(sorted(final['ids'].tolist())),'trainingLabelAvailability':'All training dates strictly precede first evaluation date; earlier historical outcomes only.'}
  write_new(folder/f'artifact-{g}.json',{'researchOnly':True,'version':plan['version'],'model':model,'selection':trained[g],'planSha256':key,'productionActive':False,'shadowActive':False})
 freeze={g:sha(folder/f'artifact-{g}.json') for g in trained};write_new(folder/'freeze.json',{'at':stamp(),'artifacts':freeze,'noEvaluationLabelsUsedForSelection':True,'trainedThrough':POLICY['selection'][1]});events.append({'event':'parameters-frozen-before-evaluation','at':stamp()})
 # Only now open the secondary evaluation dataset. No further fitting below.
 comparisons={}
 for g,v in trained.items():
  results={}
  for label,season,bounds in [('chronologicalEvaluation','2024-25',POLICY['evaluation']),('reusedSeasonEvaluation','2025-26',POLICY['secondary'])]:
   d=period(dataset(g,season),bounds);p=predict(v['model'],d);results[label]=evaluate(d,p)
   with (folder/f'predictions-{g}-{label}.npz').open('xb') as stream:np.savez_compressed(stream,ids=d['ids'],dates=d['date'],baseline=d['p'],candidate=p,y=d['y'])
  comparisons[g]={'evaluations':results,'shadowReadiness':shadow_gate(results),'artifactSha256':freeze[g],'selected':v['selected']}
  readiness[g]={'status':'trained-research-only','shadowReadiness':comparisons[g]['shadowReadiness']}
 for g,h in freeze.items():
  if sha(folder/f'artifact-{g}.json')!=h:raise ValueError('Frozen artifact was changed during evaluation')
 plan_check(plan);events.append({'event':'identical-cohort-evaluation-complete','at':stamp()})
 report={'schemaVersion':1,'planSha256':key,'version':plan['version'],'status':'evaluated' if trained else 'readiness-only','comparisons':comparisons,'readiness':readiness,'warning':POLICY['warning'],
 'environment':{'python':sys.version,'numpy':np.__version__,'platform':platform.platform(),'seed':POLICY['seed']},'events':events,'productionModified':False,'hybridPolicyModified':False,'activeShadowModified':False}
 write_new(folder/'comparison.json',report)
 files={str(p.relative_to(folder)):sha(p) for p in folder.iterdir() if p.is_file()};write_new(folder/'manifest.json',{'files':files,'planSha256':key})
 registration=register(folder);write_new(folder/'registration.json',registration)
 return {'run':str(folder),'status':report['status'],'registeredResearchCandidates':len(registration),'shadowCandidatesRecommended':sum(c['shadowReadiness']['recommendedForShadowReview'] for c in comparisons.values())}

def validate_run(folder):
 folder=Path(folder).resolve()
 if folder.parent!= (OUT/'runs').resolve():raise ValueError('Research run must remain inside its isolated output directory')
 m=json.loads((folder/'manifest.json').read_text());plan=json.loads((folder/'plan.json').read_text());plan_check(plan)
 for f,want in m['files'].items():
  p=(folder/f).resolve()
  if p.parent!=folder or sha(p)!=want:raise ValueError('Run artifact integrity failure')
 if digest(plan)!=m['planSha256']:raise ValueError('Run plan mismatch')
 return folder,plan,json.loads((folder/'comparison.json').read_text())

def register(folder):
 from model_registry import ModelRegistry
 folder,plan,r=validate_run(folder);registry=ModelRegistry(OUT/'registry.sqlite3',ROOT);records=[]
 for g,c in r['comparisons'].items():
  artifact=folder/f'artifact-{g}.json';model=json.loads(artifact.read_text())['model'];mid='controlled-milestone-'+g if g!='SGP' else 'controlled-joint-SGP'
  metadata={'modelId':mid,'version':plan['version']+'-'+r['planSha256'][:12],'status':'research-candidate','family':model['family'],'artifactLocation':str(artifact.relative_to(ROOT.resolve())),
   'artifactSha256':sha(artifact),'integrityFiles':{str(artifact.relative_to(ROOT.resolve())):sha(artifact)},'sourceCodeSha256':plan['codeHashes'],'trainingPeriod':[model['trainedFrom'],model['trainedThrough']],
   'trainingDatasetHashes':{k:v for k,v in plan['inputAndFrozenHashes'].items() if ('2024-25' in k or '2023-24' in k) and (k.endswith('.npz') or k.endswith('.gz'))},
   'evaluationDatasetHashes':{k:v for k,v in plan['inputAndFrozenHashes'].items() if '2025-26' in k and (k.endswith('.npz') or k.endswith('.gz'))},
   'historicalValidationPeriod':[POLICY['evaluation'],POLICY['secondary']],'comparisonReport':str((folder/'comparison.json').relative_to(ROOT.resolve())),
   'shadowReadiness':c['shadowReadiness'],'activationApproved':False,'activeShadow':False,'productionActive':False,'qualification':'Numerically validated research artifact, not approval or demonstrated predictive superiority.'}
  records.append({'modelId':mid,'versionKey':registry.register(metadata),'status':'research-candidate'})
 return records

def verify(folder):
 folder,plan,r=validate_run(folder);checked=0
 for g,c in r['comparisons'].items():
  model=json.loads((folder/f'artifact-{g}.json').read_text())['model']
  for label,season,bounds in [('chronologicalEvaluation','2024-25',POLICY['evaluation']),('reusedSeasonEvaluation','2025-26',POLICY['secondary'])]:
   d=period(dataset(g,season),bounds);p=predict(model,d)
   with np.load(folder/f'predictions-{g}-{label}.npz',allow_pickle=False) as z:
    for k,v in [('ids',d['ids']),('dates',d['date']),('baseline',d['p']),('candidate',p),('y',d['y'])]:
     if not np.array_equal(z[k],v):raise ValueError('Frozen prediction reproduction failed')
   if evaluate(d,p)!=c['evaluations'][label]:raise ValueError('Evaluation reproduction failed')
   checked+=len(p)
 return {'status':'passed','identicalPredictions':checked,'sourceAndArtifactHashesVerified':True,'modelsRetrained':False,'liveRecordsRead':False}

def review(folder,group):
 folder,plan,r=validate_run(folder)
 if group not in r['comparisons']:raise ValueError('No completed candidate for this category')
 c=r['comparisons'][group]
 return {'candidate':group,'artifactSha256':c['artifactSha256'],'comparisonReport':str(folder/'comparison.json'),'planSha256':r['planSha256'],'readiness':c['shadowReadiness'],
 'approvalGranted':False,'requiredApproval':'Explicit human approval of a new prospective protocol and candidate hash. This request neither activates a model nor changes the existing pilot.',
 'productionPromotion':'Requires a separate explicit approval after prospective evidence review.'}

def main():
 parser=argparse.ArgumentParser();sub=parser.add_subparsers(dest='command',required=True)
 p=sub.add_parser('prepare');p.add_argument('--version',required=True)
 for name in ('run','verify','register','review'):
  p=sub.add_parser(name);p.add_argument('--plan' if name=='run' else '--run',required=True)
  if name=='review':p.add_argument('--group',required=True,choices=(*METRICS,'SGP'))
 a=parser.parse_args()
 if a.command=='run':raise SystemExit('Use challenger_runner.py --plan to enforce resource limits, a single-job lock and hoxbox collection guards')
 value=prepare(a.version) if a.command=='prepare' else verify(a.run) if a.command=='verify' else register(a.run) if a.command=='register' else review(a.run,a.group)
 print(json.dumps(value,indent=2,allow_nan=False))
if __name__=='__main__':main()
