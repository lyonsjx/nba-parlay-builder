"""Copy bounded, consistent research extracts; never start production collectors."""
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from probability_audit import read
from probability_repair_data import digest

# A read transaction pins the large research DB while selecting only latest
# boards and requested labels. Online-backup the small in-memory export, not
# the active 1.5GB source. This is a documented partial extract, not a recovery
# backup or a claim of atomicity across independent caches/databases.
REMOTE = r"""
from pathlib import Path
from datetime import datetime, timezone
import hashlib,json,re,sqlite3,sys,tarfile,tempfile
root=Path('/home/lyonsjx/apps/courtside');now=datetime.now(timezone.utc)
day=request['slate'];assert re.fullmatch(r'20\d\d-\d\d-\d\d',day)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def ro(name):
 p=root/'data'/name;assert p.is_file()
 c=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=3);c.execute('PRAGMA query_only=ON');c.execute('BEGIN');return c
with tempfile.TemporaryDirectory(prefix='courtside-slate-extract-') as tmp:
 out=Path(tmp);(out/'history').mkdir();cache=root/'.cache/nba'
 schedule=json.loads((cache/f'schedule_{day}.json').read_text())
 assert schedule['date']==day and len(schedule['games'])<=20
 ids=[g['id'] for g in schedule['games']];assert all(re.fullmatch(r'\d{10}',g) for g in ids)
 wanted=sorted(set(ids+request['labelGames']));assert len(wanted)<=700 and all(re.fullmatch(r'\d{10}',g) for g in wanted)
 mem=sqlite3.connect(':memory:');mem.executescript('CREATE TABLE boards(book TEXT,game_id TEXT,metric TEXT,payload TEXT);CREATE TABLE final_games(game_id TEXT PRIMARY KEY,payload TEXT);')
 src=ro('shadow_forecasts.sqlite3')
 rows=src.execute('''WITH ranked AS (SELECT s.rowid rid,ROW_NUMBER() OVER(PARTITION BY s.book,s.game_id,s.metric ORDER BY s.checked_at DESC,s.rowid DESC) rn FROM research_scans s JOIN research_runs r ON r.id=s.run_id WHERE r.slate=?) SELECT s.book,s.game_id,s.metric,s.payload FROM ranked k JOIN research_scans s ON s.rowid=k.rid WHERE k.rn=1 LIMIT 513''',(day,)).fetchall()
 assert len(rows)<=512 and sum(len(v[3]) for v in rows)<24*1024*1024
 mem.executemany('INSERT INTO boards VALUES(?,?,?,?)',rows)
 for gid in wanted:
  box=src.execute('SELECT payload FROM final_games WHERE game_id=?',(gid,)).fetchone()
  if box:mem.execute('INSERT INTO final_games VALUES(?,?)',(gid,box[0]))
 src.close()
 for gid in wanted:
  if mem.execute('SELECT 1 FROM final_games WHERE game_id=?',(gid,)).fetchone():continue
  p=cache/f'bet_result_{gid}.json'
  if p.is_file():
   raw=p.read_text();v=json.loads(raw)
   if v.get('id')==gid and v.get('status')==3:mem.execute('INSERT INTO final_games VALUES(?,?)',(gid,raw))
 mem.commit();dest=sqlite3.connect(out/'research.sqlite3');mem.backup(dest);mem.close()
 assert dest.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
 counts={t:dest.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ('boards','final_games')};dest.close()
 evidence=[];src=ro('sgp_compatibility.sqlite3')
 for gid in ids:
  for book in ('fanduel','bet365'):
   for raw, in src.execute('SELECT payload FROM observations WHERE book=? AND game_id=? ORDER BY observed_at DESC,id LIMIT 1000',(book,gid)):
    v=json.loads(raw);v.pop('notes',None);evidence.append(v)
 src.close()
 keys=set()
 for book,gid,metric,raw in rows:
  b=json.loads(raw).get('board') or {};game=b.get('game',{})
  if game.get('status')!=1 or datetime.fromisoformat(game['startsAt'].replace('Z','+00:00'))<=now:continue
  for l in b.get('rows',[]):
   r=l.get('recommendation') or {};pid=str(l.get('playerId',''))
   for k in ('currentSeason','priorSeason'):
    season=r.get(k,'');kind=r.get('seasonType','')
    if re.fullmatch(r'\d+',pid) and re.fullmatch(r'20\d\d-\d\d',season) and kind in ('Regular Season','Playoffs'):keys.add(f'{pid}_{season}_{kind.replace(" ","_")}.json')
 assert len(keys)<=1000;records=[];total=0
 for name in sorted(keys):
  p=cache/name
  if not p.is_file():records.append({'name':name,'status':'missing'});continue
  raw=p.read_bytes();total+=len(raw);assert len(raw)<2*1024*1024 and total<48*1024*1024
  v=json.loads(raw);(out/'history'/name).write_bytes(raw)
  records.append({'name':name,'status':'copied','sha256':hashlib.sha256(raw).hexdigest(),'fetchedAt':v.get('fetchedAt')})
 (out/'history/manifest.json').write_text(json.dumps({'at':now.isoformat(),'records':records,'source':'existing cache; no refresh'}))
 pregame=root/'data/pregame-intelligence/latest.json'
 pg=json.loads(pregame.read_text()) if pregame.is_file() else {}
 for name,value in [('schedule.json',schedule),('evidence.json',evidence),('pregame.json',pg)]: (out/name).write_text(json.dumps(value))
 sources={}
 for name in request['sources']:
  p=(root/name).resolve();assert p.is_relative_to(root) and p.is_file();sources[name]=sha(p)
 m={'createdAt':now.isoformat(),'slate':day,'release':json.loads((root/'deploy/release.json').read_text())['releaseId'],
 'sourceHashes':sources,'counts':counts,'integrity':'ok','partialExtract':True,
 'boundary':'Latest boards and requested final boxes in one read transaction; separate compatibility transaction and individual cache reads. Small selected-table export copied with SQLite online backup. Not a full recovery backup or cross-file atomic snapshot.',
 'files':{str(p.relative_to(out)):sha(p) for p in out.rglob('*') if p.is_file()}}
 (out/'manifest.json').write_text(json.dumps(m))
 with tarfile.open(fileobj=sys.stdout.buffer,mode='w|gz') as tar:
  for p in sorted(out.rglob('*')):
   if p.is_file():tar.add(p,arcname=str(p.relative_to(out)),recursive=False)
"""


def verify(folder):
    folder = Path(folder)
    m = json.loads((folder/'manifest.json').read_text())
    for name, expected in m['files'].items():
        p = (folder/name).resolve()
        if not p.is_relative_to(folder.resolve()) or digest(p) != expected:
            raise ValueError('extract_hash_mismatch')
    with read(folder/'research.sqlite3') as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('extract_integrity_failure')
        counts = {t: db.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ('boards','final_games')}
    if counts != m['counts']:
        raise ValueError('extract_inventory_mismatch')
    return m


def pull(output, slate, sources, label_games=()):
    output = Path(output).resolve()
    if not output.is_relative_to(ROOT/'reports/probability-repair'):
        raise ValueError('research_output_required')
    output.mkdir(parents=True, exist_ok=False)
    request = {'slate':slate, 'sources':list(sources), 'labelGames':sorted(set(label_games))}
    script = 'request='+repr(request)+'\n'+REMOTE
    result = subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','hoxbox','python3','-B','-'],
                            input=script.encode(), capture_output=True, timeout=60, check=True)
    if len(result.stdout)>64*1024*1024:
        raise ValueError('transfer_size_limit')
    total = 0
    with tarfile.open(fileobj=io.BytesIO(result.stdout), mode='r:gz') as tar:
        for member in tar:
            dest = (output/member.name).resolve();total += member.size
            if not member.isfile() or not dest.is_relative_to(output) or total>96*1024*1024:
                raise ValueError('invalid_extract_member')
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open('xb') as stream:
                stream.write(tar.extractfile(member).read())
    manifest = verify(output)
    (output/'OFFHOST-VERIFIED.json').write_text(json.dumps({'status':'VERIFIED',
        'verifiedAt':datetime.now(timezone.utc).isoformat(),'manifestSha256':digest(output/'manifest.json'),
        'bytes':total,'source':manifest},indent=2)+'\n')
    return manifest


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('output');p.add_argument('--slate',required=True)
    a=p.parse_args()
    from whole_slate_trial import selector_sources
    print(json.dumps(pull(a.output,a.slate,selector_sources()),indent=2))
