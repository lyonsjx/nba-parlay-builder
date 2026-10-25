"""Allowlisted, hash-checked historical inputs for isolated challenger studies."""
from pathlib import Path
from datetime import date
import gzip,hashlib,json
import numpy as np
from contextual_data import logical_hash,FEATURE_NAMES
from joint_models import features,FEATURE_NAMES as JOINT_NAMES
ROOT=Path(__file__).resolve().parent
METRICS=('PTS','REB','AST','FG3M')
POLICY={'id':'controlled-challengers-v1','seed':20261024,'reservedFrom':'2026-07-01','reservedUntil':None,
 'reservation':'Entire current 2026-27 prospective season remains validation-only; no automatic release or rolling cutoff.',
 'train':['2024-10-22','2024-12-31'],'selection':['2025-01-01','2025-02-14'],
 'evaluation':['2025-02-15','2025-04-13'],'secondary':['2025-10-21','2026-04-12'],
 'ridges':[.01,.1],'families':['calibration','structure'],'bootstrapRepetitions':1000,
 'trainingMinimum':{'individual':1000,'joint':300,'dates':30,'games':50,'eachOutcome':50},
 'selectionMinimum':{'individual':300,'joint':100,'dates':14,'games':30,'eachOutcome':20},
 'shadowMinimum':{'individual':2000,'joint':500,'dates':60,'games':100,'eachOutcome':100,'overlapComponents':6},
 'shadowImprovement':{'minimumBrierGain':.0001,'maxLogLossIncrease':0.,'maxEceIncrease':.005},
 'warning':'Every historical season/period has already been inspected. These are reused retrospective benchmarks, not untouched holdouts.',
 'activation':'No activation implementation. New shadow experiment and production promotion each require explicit human approval.'}

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def encode(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(v):return hashlib.sha256(encode(v).encode()).hexdigest()
def validate_policy(p):
 if p!=POLICY:raise ValueError('Unknown or changed policy: implement a new reviewed version; do not retune this version')
 last=None
 for k in ('train','selection','evaluation','secondary'):
  start,end=p[k];date.fromisoformat(start);date.fromisoformat(end)
  if start>end or end>=p['reservedFrom'] or last and start<=last:raise ValueError('Chronological overlap or reserved evaluation data')
  last=end

def sources():
 meta=json.loads((ROOT/'reports/contextual-milestones/data/dataset.json').read_text())
 for value in meta['inputs'].values():
  if sha(ROOT/value['archive'])!=value['sha256']:raise ValueError('Raw history no longer matches audited dataset provenance')
 files=['recommendations.py','analytics.py','backtest.py','joint_data.py','joint_models.py','joint_evaluation.py','contextual_data.py',
 'shadow_pilot.py','shadow_pilot_evaluation.py','model_registry.py','docs/model-health-models.json',
 'reports/shadow-validation/three-model-pilot/hybrid-policy.json',
 'reports/joint-probability-2025-26/dataset-2024-25.json','reports/joint-probability-2025-26/dataset-2025-26.json',
 'reports/contextual-milestones/data/dataset.json']
 files += [f'data/backtests/nba_{s}_Regular_Season.json.gz' for s in ('2023-24','2024-25','2025-26')]
 files += [f'reports/contextual-milestones/data/{s}-{m}.npz' for s in ('2024-25','2025-26') for m in METRICS]
 files += [f'reports/joint-probability-2025-26/tickets-{s}.jsonl.gz' for s in ('2024-25','2025-26')]
 definitions=json.loads((ROOT/'docs/model-health-models.json').read_text())
 for model in definitions['models']:
  for f,want in model['integrityFiles'].items():
   if sha(ROOT/f)!=want:raise ValueError('Frozen baseline integrity failure: '+f)
   files.append(f)
 return {f:sha(ROOT/f) for f in sorted(set(files))}

def verify_sources(expected):
 if sources()!=expected:raise ValueError('Input/baseline hashes changed; create a new reviewed plan')

def individual(season,metric):
 if season not in ('2024-25','2025-26') or metric not in METRICS:raise ValueError('Historical allowlist only; live/prospective inputs forbidden')
 meta=json.loads((ROOT/'reports/contextual-milestones/data/dataset.json').read_text())
 if meta['featureNames']!=list(FEATURE_NAMES):raise ValueError('Context feature schema mismatch')
 with np.load(ROOT/f'reports/contextual-milestones/data/{season}-{metric}.npz',allow_pickle=False) as z:d={k:z[k] for k in z.files}
 if logical_hash(d)!=meta['seasons'][season]['logicalDatasetHashes'][metric]:raise ValueError('Logical dataset hash mismatch')
 if np.any(d['contextThrough']>=d['date']):raise ValueError('Context is not strictly earlier than forecast date')
 if np.any(d['date']>=POLICY['reservedFrom']):raise ValueError('Prospective reservation violated')
 rep=d['representative'];d={k:v[rep] for k,v in d.items()}
 ids=[digest([str(a),str(b),metric,int(c)]) for a,b,c in zip(d['player'],d['game'],d['target'])]
 rows=[{'id':i,'date':str(day),'players':[str(p)],'games':[str(g)]} for i,day,p,g in zip(ids,d['date'],d['player'],d['game'])]
 out={'date':d['date'],'ids':np.array(ids),'p':d['p'],'y':d['y'],'X':d['X'],'rows':rows,'featureNames':list(FEATURE_NAMES),'family':'individual','group':metric,'legCount':np.ones(len(ids),int)}
 validate(out);return out

def joint(season):
 if season not in ('2024-25','2025-26'):raise ValueError('Historical allowlist only; prospective tickets are never training inputs')
 folder=ROOT/'reports/joint-probability-2025-26';path=folder/f'tickets-{season}.jsonl.gz';meta=json.loads((folder/f'dataset-{season}.json').read_text())
 if sha(path)!=meta['ticketSha256']:raise ValueError('Historical ticket archive hash mismatch')
 rows=[];seen={};quality={'ungradable':0,'multipleGames':0,'duplicateTickets':0}
 with gzip.open(path,'rt') as stream:
  for n,line in enumerate(stream):
   if n>=200000:raise ValueError('Ticket input cap reached; no silent truncation')
   r=json.loads(line);day=r['date'];date.fromisoformat(day)
   if day>=POLICY['reservedFrom'] or any(l['latestHistoryDate']>=day for l in r['legs']):raise ValueError('Future or reserved ticket data')
   if r['outcome'] is None:quality['ungradable']+=1;continue
   if len({l['gameId'] for l in r['legs']})!=1:quality['multipleGames']+=1;continue
   contracts=sorted((str(l['gameId']),str(l['playerId']),l['metric'],l['threshold']) for l in r['legs'])
   if len(contracts)!=len(set(contracts)):raise ValueError('Duplicate contract in ticket')
   identity=digest([day,contracts]);signature=digest([r['independence'],r['outcome'],r['legs']])
   if identity in seen:
    if seen[identity]!=signature:raise ValueError('Conflicting duplicate ticket')
    quality['duplicateTickets']+=1;continue
   seen[identity]=signature
   if abs(float(np.prod([l['probability'] for l in r['legs']]))-r['independence'])>1e-12:raise ValueError('Independence baseline mismatch')
   rows.append({**r,'id':identity,'players':sorted({str(l['playerId']) for l in r['legs']}),'games':sorted({str(l['gameId']) for l in r['legs']})})
 out={'date':np.array([r['date'] for r in rows]),'ids':np.array([r['id'] for r in rows]),'p':np.array([r['independence'] for r in rows]),'y':np.array([r['outcome'] for r in rows]),
  'X':np.array([features(r['legs']) for r in rows]),'rows':rows,'featureNames':list(JOINT_NAMES),'family':'joint','group':'SGP','legCount':np.array([len(r['legs']) for r in rows]),'quality':quality}
 validate(out);return out

def validate(d):
 n=len(d['p'])
 if len(set(d['ids']))!=n or len(d['y'])!=n or d['X'].shape!=(n,len(d['featureNames'])):raise ValueError('Invalid row identity or feature shape')
 if not np.isfinite(d['X']).all() or not np.isfinite(d['p']).all() or np.any((d['p']<=0)|(d['p']>=1)) or np.any((d['y']!=0)&(d['y']!=1)):raise ValueError('Invalid features, probability or outcome')
 for s in d['date']:date.fromisoformat(str(s))

def take(d,mask):
 ix=np.flatnonzero(mask);out={k:(v[ix] if isinstance(v,np.ndarray) else [v[i] for i in ix] if k=='rows' else v) for k,v in d.items()};return out

def period(d,bounds):return take(d,(d['date']>=bounds[0])&(d['date']<=bounds[1]))
def primary(d):return (d['p']>=.7)&(d['p']<.9) if d['family']=='individual' else np.isin(d['legCount'],[6,7])
def evidence(d,stage):
 rule=POLICY[stage+'Minimum'];n=len(d['p']);y=d['y'];games=len({g for r in d['rows'] for g in r['games']});dates=len(set(d['date']))
 count={'n':n,'dates':dates,'games':games,'successes':int(y.sum()),'failures':int(n-y.sum())};requirements={'n':rule[d['family']],'dates':rule['dates'],'games':rule['games'],'successes':rule['eachOutcome'],'failures':rule['eachOutcome']}
 return {'counts':count,'minimums':requirements,'eligible':all(count[k]>=v for k,v in requirements.items()),'gaps':[f'{k}: {count[k]}/{v}' for k,v in requirements.items() if count[k]<v]}
