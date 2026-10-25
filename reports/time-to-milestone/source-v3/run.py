"""Versioned chronological pilot. Reads frozen baselines; never trains on 2026-27."""
import os
os.environ.setdefault('OPENBLAS_NUM_THREADS','1');os.environ.setdefault('VECLIB_MAXIMUM_THREADS','1')
import argparse,json,gzip,sys,hashlib,collections,time
from pathlib import Path
from datetime import datetime,timezone
import numpy as np
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(Path(__file__).parent))
from ttm import reconstruct,describe,GRID,VERSION
from model import train,predict,metrics,paired,paired_loss,LAMBDAS,CHECKPOINTS
from courtside_replay import digest
FEATURES=['intercept','logPastTimingAppearances','pastHitRate','pastHalftimeRate','pastMedianCompletionOver48','pastLateShare','pastMinutesMeanOver48','pastMinutesSDOver48','recentMinutesChangeOver48','currentSeasonNOver20','noPastTiming','fewPastMinutes']

def load_baselines():
 result={};sources={}
 for season in ('2024-25','2025-26'):
  for metric in GRID:
   p=ROOT/f'reports/contextual-milestones/data/{season}-{metric}.npz';sources[str(p.relative_to(ROOT))]=hashlib.sha256(p.read_bytes()).hexdigest()
   with np.load(p,allow_pickle=False) as source:
    z={k:source[k] for k in source.files}
   from contextual_data import logical_hash
   manifest=json.loads((ROOT/'reports/contextual-milestones/data/dataset.json').read_text())
   if logical_hash(z)!=manifest['seasons'][season]['logicalDatasetHashes'][metric]:raise ValueError('Frozen Bayesian dataset integrity mismatch')
   if np.any(z['contextThrough']>=z['date']):raise ValueError('Existing context cutoff is not pregame')
   for i,gid in enumerate(z['game']):result[(str(gid),str(z['player'][i]),metric,int(z['target'][i]))]=(float(z['p'][i]),int(z['y'][i]),float(z['currentN'][i]))

 return result,sources

def make_dataset(folder,output):
 plan=json.loads((folder/'plan.json').read_text());baselines,source_hashes=load_baselines();source_hashes.update(plan['inputHashes']);minutes=collections.defaultdict(list)
 for season in ('2023-24','2024-25','2025-26'):
  p=ROOT/f'data/backtests/nba_{season}_Regular_Season.json.gz';source_hashes[str(p.relative_to(ROOT))]=hashlib.sha256(p.read_bytes()).hexdigest()
  for g in json.load(gzip.open(p,'rt'))['rows']:
   v=g.get('MIN')
   if isinstance(v,(int,float)) and not isinstance(v,bool) and 0<v<=80:minutes[str(g['PLAYER_ID'])].append((g['GAME_DATE'],float(v)))
 for v in minutes.values():v.sort()
 past=collections.defaultdict(list);dataset={m:[] for m in GRID};counts=collections.Counter();summaries=[];all_rows=[]
 for g in sorted(plan['games'],key=lambda g:(g['date'],g['gameId'])):
  if g['date']>='2026-07-01':raise ValueError('Current prospective period is reserved')
  path=folder/(g['gameId']+'.json')
  if not path.exists():counts['missing-game']+=1;continue
  source_hashes[str(path.resolve().relative_to(ROOT))]=hashlib.sha256(path.read_bytes()).hexdigest()
  try:rows=reconstruct(g,json.loads(path.read_text()))
  except (ValueError,KeyError,TypeError):counts['unreconstructable-game']+=1;continue
  all_rows.extend(rows);summaries.append({'gameId':g['gameId'],'date':g['date'],'phase':g['phase'],'quality':dict(collections.Counter(r['dataQuality'] for r in rows))})
  pending=[]
  for r in rows:
   counts[r['dataQuality']]+=1
   if not r['exactTiming']:continue
   key=(r['playerId'],r['metric'],r['threshold']);prior=[v for v in past[key] if v['date']<g['date']];base=baselines.get((g['gameId'],*key))
   if base is None:counts['no-frozen-baseline']+=1;pending.append((key,r));continue
   p,y,current_n=base
   if y!=r['finalHit']:counts['frozen-outcome-revision-mismatch']+=1;pending.append((key,r));continue
   if not 0<p<1:counts['invalid-baseline-probability']+=1;pending.append((key,r));continue
   recent=[v for day,v in minutes[r['playerId']] if day<g['date']][-20:];m10=recent[-10:];m5=recent[-5:];hits=[v['actualElapsedGameMinutes'] for v in prior if v['finalHit']]
   mean=lambda v:sum(v)/len(v) if v else 0.
   x=[1.,float(np.log1p(len(prior))),mean([v['finalHit'] for v in prior]),mean([v['checkpointOutcomes'][1] for v in prior]),float(np.median(hits))/48 if hits else 0.,mean([43<=v<=48 for v in hits]),mean(m10)/48,float(np.std(m10,ddof=1))/48 if len(m10)>1 else 0.,(mean(m5)-mean(recent))/48,current_n/20,float(not prior),float(len(m10)<5)]
   through=max([v['date'] for v in prior]+[day for day,v in minutes[r['playerId']] if day<g['date']],default=None)
   if through and through>=g['date']:raise ValueError('Future timing/minutes feature')
   dataset[r['metric']].append({'gameId':g['gameId'],'playerId':r['playerId'],'threshold':r['threshold'],'date':g['date'],'phase':g['phase'],'p':p,'y':y,'t':r['actualElapsedGameMinutes'] if y else 1e9,'X':x,'featureThrough':through,'quality':r['dataQuality']})
   pending.append((key,r))
  for k,r in pending:past[k].append(r)
 output.mkdir(parents=True,exist_ok=True)
 with gzip.open(output/'outcomes.jsonl.gz','wt') as f:
  for row in all_rows:f.write(json.dumps(row,separators=(',',':'),allow_nan=False)+'\n')
 for metric,rows in dataset.items():
  with gzip.open(output/(metric+'.jsonl.gz'),'wt') as f:
   for row in rows:f.write(json.dumps(row,separators=(',',':'),allow_nan=False)+'\n')
 metadata={'version':VERSION,'sourceHashes':source_hashes,'quality':dict(counts),'games':summaries,'modelFeatures':FEATURES,'sourcePlan':plan,'outcomeRows':len(all_rows),'sourceTimingReconstruction':'Retrospective latest-revision NBA data, not contemporaneously archived pregame timing forecasts.','prospectiveDataUsedForTraining':False,'descriptive':{m:describe([r for r in all_rows if r['metric']==m]) for m in GRID}}
 # Per-category margins remain in their own units; never pool them across stats.
 (output/'dataset.json').write_text(json.dumps(metadata,indent=2,allow_nan=False));return dataset,metadata

def arrays(rows):
 return np.array([r['X'] for r in rows]),np.array([r['p'] for r in rows]),np.array([r['y'] for r in rows],float),np.array([r['t'] for r in rows]),np.array([r['date'] for r in rows])

def evaluate(rows,model):
 X,p,y,t,dates=arrays(rows);candidate,F=predict(model,X,p);Z=((t[:,None]<=CHECKPOINTS[None,:])&(y[:,None]==1)).astype(float);band=(p>=.7)&(p<=.9)
 return {'baseline':metrics(y,p),'candidate':metrics(y,candidate),'paired':paired(y,p,candidate,dates),'baseline70to90':{'baseline':metrics(y[band],p[band]),'candidate':metrics(y[band],candidate[band]),'paired':paired(y[band],p[band],candidate[band],dates[band])},'checkpointBrier':{str(cp):float(np.mean((F[:,i]-Z[:,i])**2)) for i,cp in enumerate(CHECKPOINTS)},'monotoneCDF':bool(np.all(np.diff(F,axis=1)>=-1e-10)),'futureOTDurationUsedAsFeature':False,'checkpointCalibration':{str(cp):{'candidate':metrics(Z[:,i],F[:,i]),'bayesianWithPooledTiming':metrics(Z[:,i],p*np.array(model['baselineConditionalCDF'])[i])} for i,cp in enumerate(CHECKPOINTS)},'pooledEmpiricalCheckpointBrier':float(np.mean((np.array(model['pooledEmpiricalCDF'])[None,:]-Z)**2)),'timingBrierPaired':paired_loss(np.mean((F-Z)**2-(p[:,None]*np.array(model['baselineConditionalCDF'])[None,:]-Z)**2,axis=1),dates)}

def run(folder,out):
 folder,out=folder.resolve(),out.resolve()
 frozen=json.loads((ROOT/'deploy/artifacts.json').read_text())
 expected={**frozen['frozenFiles'],**frozen['historicalDatasets']}
 for f,h in expected.items():
  if hashlib.sha256((ROOT/f).read_bytes()).hexdigest()!=h:raise ValueError('Protected input changed: '+f)
 code={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [*(Path(__file__).parent/f for f in ['collect.py','ttm.py','model.py','run.py']),ROOT/'courtside_replay.py']}
 if out.exists():raise ValueError('Do not overwrite a versioned research run.')
 out.mkdir(parents=True);start=time.monotonic();dataset,meta=make_dataset(folder,out/'data');result={};artifacts={}
 for metric,rows in dataset.items():
  groups={k:[r for r in rows if r['phase']==k] for k in ['training','selection','evaluation','secondary']}
  def evidence(part,min_dates,min_games,min_rows,min_class):return len({r['date'] for r in part})>=min_dates and len({r['gameId'] for r in part})>=min_games and len(part)>=min_rows and sum(r['y'] for r in part)>=min_class and sum(1-r['y'] for r in part)>=min_class
  if not evidence(groups['training'],30,50,1000,50) or not evidence(groups['selection'],14,20,300,20):
   result[metric]={'status':'readiness-only','counts':{k:len(v) for k,v in groups.items()},'reason':'Frozen challenger-style evidence floors not met. No forced fit.'};continue
  X,p,y,t,d=arrays(groups['training']);candidates=[]
  for lam in LAMBDAS:
   model=train(X,p,y,t,lam);dev=evaluate(groups['selection'],model);candidates.append((model,dev))
  # Tuning only on chronological development, never the evaluation/secondary period.
  selected=min(candidates,key=lambda v:(v[1]['candidate']['brier'],v[1]['candidate']['logLoss'],v[0]['lambda']))
  selected_model,dev=selected;artifact={'version':VERSION+'-'+metric,'metric':metric,'model':selected_model,'features':FEATURES,'trainingThrough':'2024-12-31','lambdaSelectedThrough':'2025-02-14','researchOnly':True,'shadowActivation':False,'productionActivation':False,'datasetHash':digest(meta['sourceHashes'])};artifacts[metric]=artifact;(out/('artifact-'+metric+'.json')).write_text(json.dumps(artifact,indent=2))
  result[metric]={'status':'research-evaluated','selectedLambda':selected_model['lambda'],'selection':dev,'lambdaComparisons':[{'lambda':m['lambda'],'selection':v['candidate']} for m,v in candidates],'evaluation':evaluate(groups['evaluation'],selected_model),'secondary':evaluate(groups['secondary'],selected_model),'lambdaZeroEvaluation':evaluate(groups['evaluation'],candidates[0][0]),'timingVersusFinalOnly':paired(arrays(groups['evaluation'])[2],predict(candidates[0][0],arrays(groups['evaluation'])[0],arrays(groups['evaluation'])[1])[0],predict(selected_model,arrays(groups['evaluation'])[0],arrays(groups['evaluation'])[1])[0],arrays(groups['evaluation'])[4]),'counts':{k:len(v) for k,v in groups.items()}}
 report={'version':VERSION,'results':result,'durationSeconds':round(time.monotonic()-start,2),'seed':20261025,'chronology':meta['sourcePlan']['phases'],'inspectedHoldoutWarning':meta['sourcePlan']['retrospectiveWarning'],'prospectivePeriodReservedFrom':'2026-07-01','prospectiveDataUsedForTraining':False,'productionModelsChanged':False,'optimizerChanged':False,'shadowModelsChanged':False,'sweatScore':'Deferred: source brief is truncated before any definition or activation requirements.','modelPromotionRecommended':False,'codeHashes':code,'python':sys.version,'numpy':np.__version__,'protectedHashes':expected}
 for f,h in {**expected,**code}.items():
  if hashlib.sha256((ROOT/f).read_bytes()).hexdigest()!=h:raise ValueError('Source/input changed while research ran: '+f)
 (out/'results.json').write_text(json.dumps(report,indent=2,allow_nan=False));(out/'manifest.json').write_text(json.dumps({'files':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest() for p in out.rglob('*') if p.is_file()}},indent=2));print(json.dumps({'out':str(out),'durationSeconds':report['durationSeconds'],'results':{m:{'status':v['status'],'lambda':v.get('selectedLambda'),'counts':v['counts']} for m,v in result.items()}}),flush=True)

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--input',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();run(a.input,a.out)
