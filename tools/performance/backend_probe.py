"""Black-Box-only read query/settlement fixture benchmark. Never opens a live DB."""
import argparse,contextlib,json,sqlite3,statistics,sys,tempfile,time
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from shadow_forecasts import ShadowStore,encode

def measure(fn,n=5):
 times=[]
 for _ in range(n):
  start=time.perf_counter();result=fn();times.append((time.perf_counter()-start)*1000)
 return {'n':n,'p50Ms':statistics.median(times),'maxMs':max(times),'p95Ms':None if n<20 else sorted(times)[int(n*.95)],'samplesMs':times},result

def main():
 p=argparse.ArgumentParser();p.add_argument('--snapshot',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
 db=sqlite3.connect((a.snapshot/'shadow_forecasts.sqlite3').resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
 bounds=('2026-10-26T04:00:00+00:00','2026-10-27T04:00:00+00:00')
 old="SELECT json_remove(payload,'$.board') FROM research_scans WHERE checked_at>=? AND checked_at<? ORDER BY checked_at"
 new="""WITH ranked AS (SELECT rowid AS scan_id,ROW_NUMBER() OVER(PARTITION BY game_id,book,metric ORDER BY checked_at DESC,rowid DESC) AS position FROM research_scans WHERE checked_at>=? AND checked_at<?) SELECT json_remove(s.payload,'$.board') FROM ranked r JOIN research_scans s ON s.rowid=r.scan_id WHERE r.position=1 ORDER BY s.checked_at,s.rowid"""
 def query(sql):
  values={}
  for row in db.execute(sql,bounds):
   v=json.loads(row[0]);values[(v['gameId'],v['book'],v['metric'])]=v
  return values
 result={'snapshot':a.snapshot.name,'sourceReadOnly':True,'schemaMigrations':0,'benchmarks':{},'plans':{}}
 for name,sql in [('reportScansBefore',old),('reportScansRankedCandidate',new)]:
  result['benchmarks'][name],value=measure(lambda:query(sql));result['plans'][name]=db.execute('EXPLAIN QUERY PLAN '+sql,bounds).fetchall()
  if name=='reportScansBefore':previous=value
  else:assert value==previous,'selected scan payloads changed'
 result['sameLatestScans']=True;result['latestScans']=len(previous)
 source=db.execute('SELECT id,identity,book,slate,predicted_at,eligible,is_primary,settlement FROM forecasts').fetchall();db.close()
 # Minimal mutable fixture uses real settlement payloads, no immutable model bytes.
 with tempfile.TemporaryDirectory(prefix='courtside-perf-') as temp:
  store=ShadowStore(Path(temp)/'settlement.sqlite3')
  with store.connect() as c:c.executemany('INSERT INTO forecasts(id,identity,book,slate,predicted_at,eligible,is_primary,settlement,payload) VALUES(?,?,?,?,?,?,?,?,?)',[(*r,'{}') for r in source])
  values=[(r[0],json.loads(r[7])) for r in source];values=[(k,v if 'status' in v else {'status':'pending','checkedAt':None}) for k,v in values]
  now=datetime(2026,10,26,20,tzinfo=timezone.utc)
  def run():
   if hasattr(store,'save_settlements'):store.save_settlements(iter(values),now)
   else:
    for k,v in values:store.save_settlement(k,v,now)
  result['benchmarks']['settlementWrites'],_=measure(run,3)
  with store.connect() as c:
   result['integrity']=c.execute('PRAGMA integrity_check').fetchone()[0];result['synchronous']=c.execute('PRAGMA synchronous').fetchone()[0];result['journalMode']=c.execute('PRAGMA journal_mode').fetchone()[0]
  result['settlementRows']=len(values);result['settlementMode']='batches' if hasattr(store,'save_settlements') else 'per-row'
 a.out.write_text(json.dumps(result,indent=2));print(json.dumps({k:v for k,v in result.items() if k!='plans'},indent=2))
if __name__=='__main__':main()
