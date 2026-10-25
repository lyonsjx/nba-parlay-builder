"""Read-only chronology, reproducibility and preservation audit."""
from pathlib import Path
import sys,json,hashlib
import numpy as np
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));OUT=Path(__file__).parent
from expected_minutes_research import source_hashes,load
from contextual_data import logical_hash,digest
lock=json.loads((OUT/'development-lock.json').read_text());selection=json.loads((OUT/'minutes-selection.json').read_text());cross=json.loads((OUT/'minutes-crossfit.json').read_text());dataset=json.loads((OUT/'data/dataset.json').read_text())
assert lock['sourceHashes']==selection['sourceHashes']==cross['sourceHashes']==source_hashes()
for season in dataset['seasons']:
 d=load(season);assert logical_hash(d)==dataset['seasons'][season]['logicalHash'];assert (d['through']<d['date']).all();assert (d['teamThrough']<d['date']).all()
 for record in dataset['inputs'].values():assert digest(ROOT/record['archive'])==record['sha256']
for f in cross['folds']:assert f['trainedThrough']<f['firstPredictionDate']
forecasts={}
for season in ('2024-25','2025-26'):
 with np.load(OUT/'data'/f'{season}-minutes-forecasts.npz') as z:forecasts[season]={k:z[k] for k in z.files}
 assert (forecasts[season]['calibrationThrough']<load(season)['date']).all()
assert logical_hash(forecasts['2024-25'])==cross['forecastHash']
assert max(r[0] for r in cross['frozenResidualBank'])<min(load('2025-26')['date'])
assert cross['finalModel']['trainedThrough']<min(load('2025-26')['date'])
ctx=json.loads((ROOT/'reports/contextual-milestones/development-lock.json').read_text());matched={}
for metric in ('PTS','REB','AST','FG3M'):
 with np.load(OUT/'data'/f'2025-26-{metric}-probabilities.npz') as z:new={k:z[k] for k in z.files}
 with np.load(ROOT/'reports/contextual-milestones/data'/f'2025-26-{metric}.npz') as z:p=z['p']
 with np.load(ROOT/'reports/contextual-milestones/data'/f'2025-26-{metric}-predictions.npz') as z:q=z[ctx['metrics'][metric]['selectedContext'].split(':')[0]]
 assert np.array_equal(p,new['bayesian']);assert np.array_equal(q,new['matchup']);matched[metric]=len(p)
before=json.loads((OUT/'before/manifest.json').read_text());changed=[p for p,h in before.items() if p!='README.md' and digest(ROOT/p)!=h];assert not changed,changed
result={'status':'passed','sourceHashesMatch':True,'rawInputHashesMatch':True,'logicalDatasetHashesMatch':True,'pregamePlayerAndTeamDateViolations':0,
 'monthlyMinutesTrainingDateViolations':0,'uncertaintyCalibrationDateViolations':0,'evaluationCalibrationFrozenBeforeSeason':True,
 'originalBayesianAndMatchupForecastsMatchExactly':matched,'priorFilesChecked':len(before),'unexpectedPriorFileChanges':changed,
 'productionActivation':False,'shadowActivation':False,'registryChanges':False,'deployment':False}
(OUT/'verification.json').write_text(json.dumps(result,indent=2)+'\n');print(result)
