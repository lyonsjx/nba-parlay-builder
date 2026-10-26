"""Read-only SQLite inventory and reproducible snapshot profiling; Black-Box only."""
import argparse,cProfile,contextlib,hashlib,io,json,os,platform,pstats,sqlite3,statistics,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from market_snapshot_reader import research_boards
from shadow_forecasts import ShadowStore,Controls

def stats(values):
 s=sorted(values);return {'n':len(s),'p50Ms':statistics.median(s),'p95Ms':s[min(len(s)-1,int(len(s)*.95))] if len(s)>=20 else None,'maxMs':max(s),'samplesMs':values}
def measured(fn,n):
 vals=[]
 for _ in range(n):
  start=time.perf_counter();result=fn();vals.append((time.perf_counter()-start)*1000)
 return stats(vals),result
@contextlib.contextmanager
def readonly(path):
 db=sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True);db.row_factory=sqlite3.Row
 try:yield db
 finally:db.close()
def main():
 p=argparse.ArgumentParser();p.add_argument('--snapshot',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--samples',type=int,default=20);a=p.parse_args();assert 1<=a.samples<=30
 out={'machine':platform.node(),'python':platform.python_version(),'snapshot':a.snapshot.name,'readOnly':True,'cache':'first read separately; subsequent OS/database caches warm; no OS cache flush','databases':{},'benchmarks':{}}
 for path in sorted(a.snapshot.glob('*.sqlite3')):
  with readonly(path) as db:
   tables=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
   out['databases'][path.name]={'bytes':path.stat().st_size,'pageSize':db.execute('PRAGMA page_size').fetchone()[0],'pageCount':db.execute('PRAGMA page_count').fetchone()[0],'journalModeInBackup':db.execute('PRAGMA journal_mode').fetchone()[0],'tables':{t:{'rows':db.execute('SELECT count(*) FROM "'+t.replace('"','""')+'"').fetchone()[0],'indexes':[dict(r) for r in db.execute('PRAGMA index_list("'+t.replace('"','""')+'")')]} for t in tables}}
 path=a.snapshot/'shadow_forecasts.sqlite3'
 with readonly(path) as db:
  trace=[];db.set_trace_callback(trace.append)
  out['benchmarks']['marketQueryFirst'],rows=measured(lambda:research_boards(db,'2026-10-26','fanduel'),1)
  db.set_trace_callback(None);sql=trace[-1];out['marketQueryPlan']=[dict(r) for r in db.execute('EXPLAIN QUERY PLAN '+sql)];out['marketQuerySQL']=sql
  out['benchmarks']['marketQueryWarm'],rows=measured(lambda:research_boards(db,'2026-10-26','fanduel'),a.samples)
  out['marketPayloadBytes']=sum(len(r[0].encode()) for r in rows);out['marketBoards']=len(rows)
  out['benchmarks']['marketJSONAllBoards'],decoded=measured(lambda:[json.loads(r[0]) for r in rows],a.samples)
  out['selectedGameBoards']=sum(d.get('gameId')=='0022600121' for d in decoded)
 store=ShadowStore.__new__(ShadowStore);store.path=path;store.controls=Controls();store.connect=lambda:readonly(path)
 out['benchmarks']['shadowRecords'],records=measured(store.records,a.samples)
 out['shadowRows']=len(records)
 profiler=cProfile.Profile();profiler.enable();store.records();[json.loads(r[0]) for r in rows];profiler.disable();stream=io.StringIO();pstats.Stats(profiler,stream=stream).sort_stats('cumulative').print_stats(35);out['profile']=stream.getvalue()
 a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(out,indent=2));print(json.dumps({'databases':len(out['databases']),'marketBoards':out['marketBoards'],'marketPayloadBytes':out['marketPayloadBytes'],'benchmarks':{k:{x:y for x,y in v.items() if x!='samplesMs'} for k,v in out['benchmarks'].items()}},indent=2))
if __name__=='__main__':main()
