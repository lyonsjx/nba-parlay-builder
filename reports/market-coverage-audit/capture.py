"""Preserve existing cache/scan evidence before any refresh. Never reads credentials."""
from pathlib import Path
from datetime import datetime,timezone
import json,hashlib,sqlite3,tarfile
root=Path('/home/lyonsjx/apps/courtside');out=Path('/tmp/courtside-coverage-evidence');out.mkdir(exist_ok=True)
def save(name,v):
 p=out/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,separators=(',',':'))+'\n')
s=json.loads((root/'.cache/nba/schedule_2026-10-24.json').read_text());games=[g for g in s['games'] if (g['away']['abbreviation'],g['home']['abbreviation']) in [('MIL','PHI'),('MIA','CHA')]];save('schedule.json',s);gids={g['id'] for g in games}
for folder,file,target in [('fanlinewire','board.json','raw-fanlinewire.json'),('bet365','board_v1.json','raw-moviodds.json')]:
 p=root/'.cache'/folder/file
 if p.exists():
  v=json.loads(p.read_text());v.pop('keyId',None);save(target,v)
for folder in ('fanlinewire','bet365','fanduel','nba'):
 for p in (root/'.cache'/folder).glob('*.json'):
  if any(gid in p.name for gid in gids) and p.name!='board.json':save('cache/'+folder+'/'+p.name,json.loads(p.read_text()))
with sqlite3.connect((root/'data/shadow_forecasts.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=10) as db:
 records=[]
 for row in db.execute('SELECT s.payload,r.id,r.status FROM research_scans s JOIN research_runs r ON r.id=s.run_id WHERE r.slate=? ORDER BY s.checked_at',('2026-10-24',)):
  d=json.loads(row[0])
  if d.get('gameId') in gids:records.append({'detail':d,'runId':row[1],'runStatus':row[2]})
 save('research-scans.json',records)
files={str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest() for p in out.rglob('*.json')}
save('manifest.json',{'capturedAt':datetime.now(timezone.utc).isoformat(),'games':games,'files':files,'source':'Existing provider caches, NBA cached context and immutable research scan payloads; no provider requests'})
with tarfile.open('/tmp/market-coverage-evidence.tgz','w:gz') as tar:
 for p in out.rglob('*.json'):tar.add(p,arcname=str(p.relative_to(out)))
print(json.dumps({'games':[(g['id'],g['away']['abbreviation'],g['home']['abbreviation']) for g in games],'files':len(files),'bytes':Path('/tmp/market-coverage-evidence.tgz').stat().st_size}))
