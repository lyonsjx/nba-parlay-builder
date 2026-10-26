"""Profile complete report computations on a verified read-only off-host snapshot."""
import argparse,cProfile,io,json,pstats,sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]));sys.path.insert(0,str(Path(__file__).resolve().parent))
from database_probe import readonly,measured
from shadow_forecasts import ShadowStore,Controls
from research_state import ResearchState
from research_scheduler import ResearchScheduler
from shadow_evaluation import evaluate
p=argparse.ArgumentParser();p.add_argument('--snapshot',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
store=ShadowStore.__new__(ShadowStore);store.path=a.snapshot/'shadow_forecasts.sqlite3';store.connect=lambda:readonly(store.path);store.controls=Controls()
state=ResearchState.__new__(ResearchState);state.store=store
scheduler=ResearchScheduler(state,None);scheduler.pool.shutdown()
result={'snapshot':a.snapshot.name,'readOnly':True,'benchmarks':{}}
for name,fn in [('schedulerReport',scheduler.report),('shadowEvaluation',lambda:evaluate(store))]:
 with patch('research_scheduler.tonight_date',return_value='2026-10-26'):
  result['benchmarks'][name],data=measured(fn,3)
  profiler=cProfile.Profile();profiler.runcall(fn);stream=io.StringIO();pstats.Stats(profiler,stream=stream).sort_stats('cumulative').print_stats(20);result[name+'Profile']=stream.getvalue()
 result[name+'JSONBytes']=len(json.dumps(data).encode())
a.out.write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
