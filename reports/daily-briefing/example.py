"""Create a real saved-evidence example in a temporary, non-authoritative fixture."""
from pathlib import Path
from datetime import datetime,timezone
from tempfile import TemporaryDirectory
import sys,json,sqlite3,subprocess,shutil,hashlib,argparse
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from daily_briefing import DailyBriefing
OUT=Path(__file__).resolve().parent
parser=argparse.ArgumentParser();parser.add_argument('--snapshot',type=Path,default=Path('/Users/jameslyons/courtside-offhost-backups/hoxbox/daily-20261025T100048.675416Z'));parser.add_argument('--at',default='2026-10-25T11:33:30+00:00');parser.add_argument('--refresh-ops',action='store_true');args=parser.parse_args();SNAP=args.snapshot.resolve();clock=datetime.fromisoformat(args.at)
def read(name,sql):
    db=sqlite3.connect((SNAP/name).as_uri()+'?mode=ro&immutable=1',uri=True)
    try:return db.execute(sql).fetchall()
    finally:db.close()
code='''from pathlib import Path
import json,urllib.request
root=Path('/home/lyonsjx/apps/courtside')
with urllib.request.urlopen('http://127.0.0.1:8766/api/data-quality',timeout=30) as r:q=json.load(r)
p=root/'.cache/nba/schedule_2026-10-24.json'
print(json.dumps({'quality':q,'schedule':json.loads(p.read_text()) if p.exists() else None}))
'''
if args.refresh_ops or not (OUT/'source-metadata.json').exists():
    r=subprocess.run(['ssh','hoxbox','python3 -'],input=code,text=True,capture_output=True,timeout=45,check=True);metadata=json.loads(r.stdout)
    (OUT/'source-metadata.json').write_text(json.dumps(metadata,indent=2)+'\n')
else:metadata=json.loads((OUT/'source-metadata.json').read_text())
receipt=json.loads((SNAP/'OFFHOST-VERIFIED.json').read_text())
for name in ('bets.sqlite3','postgame_diagnostics.sqlite3','forecasts.sqlite3'):
    assert hashlib.sha256((SNAP/name).read_bytes()).hexdigest()==receipt['databases'][name]['sha256']
with TemporaryDirectory(prefix='courtside-brief-example-') as td:
    root=Path(td);(root/'data').mkdir()
    db=sqlite3.connect(root/'data/bets.sqlite3');db.execute('create table bets(id text,created_at text,archived int,payload text,settlement text)');db.executemany('insert into bets values(?,?,?,?,?)',read('bets.sqlite3','select id,created_at,archived,payload,settlement from bets'));db.commit();db.close()
    db=sqlite3.connect(root/'data/postgame_diagnostics.sqlite3');db.executescript('create table pg_meta(key text primary key,payload text);create table pg_latest(kind text,date text,payload text);');db.executemany('insert into pg_latest values(?,?,?)',read('postgame_diagnostics.sqlite3',"select kind,date,payload from pg_latest where kind='wager'"));db.commit();db.close()
    db=sqlite3.connect(root/'data/forecasts.sqlite3');db.execute('create table mh_meta(key text,payload text)');db.executemany('insert into mh_meta values(?,?)',read('forecasts.sqlite3',"select key,payload from mh_meta where key='report'"));db.commit();db.close()
    for name in ('shadow_forecasts.sqlite3','exact_shadow.sqlite3'):
        db=sqlite3.connect(root/'data'/name);db.execute('create table final_games(game_id text)');db.executemany('insert into final_games values(?)',read(name,'select game_id from final_games'));db.commit();db.close()
    for path,value in [('.cache/data-quality/status.json',metadata['quality']),('.cache/nba/schedule_2026-10-24.json',metadata['schedule']),('docs/daily-briefing-research.json',json.loads((ROOT/'docs/daily-briefing-research.json').read_text()))]:
        p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value))
    result=DailyBriefing(root,lambda:clock).run();(OUT/'example-generation.json').write_text(json.dumps(result,indent=2)+'\n')
    if result['status']!='published':raise RuntimeError('Real saved evidence did not pass publication gate: '+str(result))
    brief=json.loads(Path(result['path']).read_text());(OUT/'example-briefing.json').write_text(json.dumps(brief,indent=2)+'\n')
    shutil.copytree(root/'web/daily-briefing-data',OUT/'fixture-data',dirs_exist_ok=True)
    (OUT/'example-provenance.json').write_text(json.dumps({'journalAndModelSnapshot':SNAP.name,'createdAt':receipt['createdAt'],'operationalMetadata':'Read-only current quality snapshot and saved schedule; its own timestamp is retained','productionWrites':0,'fixture':'Temporary minimal SQLite clones; generator writes only local derived archive/output','snapshotHashes':{n:v['sha256'] for n,v in receipt['databases'].items() if n in ('bets.sqlite3','postgame_diagnostics.sqlite3','forecasts.sqlite3')}},indent=2)+'\n')
    print('Example',brief['slateDate'],brief['state'],brief['tickets']['recordedWagers'],'wagers, confirmed',brief['financial']['confirmedTickets'])
