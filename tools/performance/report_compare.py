"""Alternate baseline/current report builds against a verified read-only snapshot."""
import argparse,hashlib,json,statistics,subprocess,sys,time,types
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from database_probe import readonly
from shadow_forecasts import ShadowStore,Controls
import shadow_evaluation
from shadow_pilot_evaluation import summary

p=argparse.ArgumentParser();p.add_argument('--snapshot',type=Path,required=True);p.add_argument('--baseline',required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
reference=types.ModuleType('baseline_pilot_evaluation')
exec(compile(subprocess.check_output(['git','show',a.baseline+':shadow_pilot_evaluation.py']),'baseline_pilot_evaluation.py','exec'),reference.__dict__)
store=ShadowStore.__new__(ShadowStore);store.path=a.snapshot/'shadow_forecasts.sqlite3';store.connect=lambda:readonly(store.path);store.controls=Controls()
samples={'before':[],'after':[]};hashes=set()
with patch.object(shadow_evaluation,'stamp',return_value=datetime.fromisoformat('2026-10-26T20:09:56.277+00:00')):
 for i in range(7):
  for name,fn in ([('before',reference.summary),('after',summary)] if i%2==0 else [('after',summary),('before',reference.summary)]):
   with patch.object(shadow_evaluation,'pilot_summary',fn):
    start=time.perf_counter();report=shadow_evaluation.evaluate(store);samples[name].append((time.perf_counter()-start)*1000)
   hashes.add(hashlib.sha256(json.dumps(report,sort_keys=True).encode()).hexdigest())
assert len(hashes)==1,'Report outputs differ'
result={'baseline':a.baseline,'snapshot':a.snapshot.name,'readOnly':True,'completeOutputIdentical':True,'outputSha256':next(iter(hashes)),
 'method':'Seven alternating pairs; same read-only snapshot and fixed clock; no persistent report cache; no numerical-library parallelism',
 'measurements':{k:{'samplesMs':v,'medianMs':statistics.median(v),'maxMs':max(v)} for k,v in samples.items()}}
a.out.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
