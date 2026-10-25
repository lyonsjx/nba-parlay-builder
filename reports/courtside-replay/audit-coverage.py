"""Black-Box-only source audit using a completed off-host wager snapshot.
No generated evidence or database is returned to production.
"""
import argparse,json,sqlite3,time,sys,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from courtside_replay import nba_evidence,build_replay,digest
p=argparse.ArgumentParser();p.add_argument('--snapshot',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
assert (a.snapshot/'COMPLETE').is_file() and (a.snapshot/'OFFHOST-VERIFIED.json').is_file()
with sqlite3.connect((a.snapshot/'bets.sqlite3').as_uri()+'?mode=ro',uri=True) as db:
 assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
 tickets=[{'id':r[0],**json.loads(r[1]),'settlement':json.loads(r[2])} for r in db.execute('select id,payload,settlement from bets where archived=0')]
script="""from pathlib import Path
import json
p=Path('/home/lyonsjx/apps/courtside/.cache/nba')
print(json.dumps({f.stem.removeprefix('bet_result_'):json.loads(f.read_text()) for f in p.glob('bet_result_*.json')}))
"""
finals=json.loads(subprocess.run(['ssh','hoxbox','python3 -'],input=script,capture_output=True,text=True,check=True).stdout)
(a.out/'final-caches.json').write_text(json.dumps(finals))
games={t['legs'][0]['gameId'] for t in tickets};evidence={};results=[];example=None;start=time.monotonic()
for gid in sorted(games):
 path=a.out/(gid+'.json')
 if path.exists():e=json.loads(path.read_text())
 else:
  try:e=nba_evidence(gid);e.update(fetchedAt=__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat());e['hash']=digest(e)
  except Exception as error:e={'error':type(error).__name__}
  path.write_text(json.dumps(e));time.sleep(.6)
 evidence[gid]=e
 for t in tickets:
  if {l['gameId'] for l in t['legs']}!={gid}:continue
  before=digest(t)
  try:
   r=build_replay(t,finals.get(gid),e)
   if r['mode']=='play-by-play' and (example is None or gid=='0022600104'):example=r
   results.append({'ticketId':t['id'],'gameId':gid,'mode':r['mode'],'frames':len(r['frames']),'legs':len(t['legs']),'timedLegs':sum(v['index'] is not None for v in r['achievements']),'issues':r['issues'],'nbaOutcome':r['nbaOutcome']})
  except Exception as error:results.append({'ticketId':t['id'],'gameId':gid,'error':str(error)})
  assert before==digest(t)
print(json.dumps({'games':len(games),'tickets':len(tickets),'modes':{k:sum(r.get('mode')==k for r in results) for k in ['play-by-play','period-only','final-only']},'seconds':round(time.monotonic()-start,2)}))
if example:(a.out.parent/'example-replay.json').write_text(json.dumps(example))
(a.out/'coverage.json').write_text(json.dumps({'snapshot':a.snapshot.name,'tickets':results,'games':len(games),'snapshotManifestHash':__import__('hashlib').sha256((a.snapshot/'manifest.json').read_bytes()).hexdigest(),'readOnlyWagers':True},indent=2))
