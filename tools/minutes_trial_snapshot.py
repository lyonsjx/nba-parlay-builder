"""Bounded online backup and existing-cache transfer for offline minutes trials."""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import json
import subprocess
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from probability_audit import read
from probability_repair_data import digest

REMOTE_SCRIPT=r'''
from pathlib import Path
from datetime import datetime,timezone
import sqlite3,json,hashlib,tempfile,re
root=Path('/home/lyonsjx/apps/courtside');source=root/'data/exact_shadow.sqlite3'
assert source.is_file() and source.stat().st_size<32*1024*1024,'snapshot_size_limit'
out=Path(tempfile.mkdtemp(prefix='courtside-minutes-research-'));(out/'history').mkdir()
s=sqlite3.connect(source.as_uri()+'?mode=ro',uri=True,timeout=3);d=sqlite3.connect(out/'exact_shadow.sqlite3')
s.backup(d,pages=128,sleep=.05);s.close();assert d.execute('pragma integrity_check').fetchone()[0]=='ok'
now=datetime.now(timezone.utc);keys=set()
for raw, in d.execute('SELECT payload FROM forecasts WHERE eligible=1'):
 p=json.loads(raw)
 if p.get('cohort',{}).get('captureSource')!='selected-game-lab-v1':continue
 for leg in p['legs']:
  if datetime.fromisoformat(leg['startsAt'].replace('Z','+00:00'))<=now:continue
  r=leg['recommendation']
  for k in ('currentSeason','priorSeason'):
   pid=str(leg['playerId']);season=r[k];kind=r['seasonType']
   assert re.fullmatch(r'[0-9]+',pid) and re.fullmatch(r'20[0-9]{2}-[0-9]{2}',season) and kind in ('Regular Season','Playoffs')
   keys.add((pid,season,kind))
assert len(keys)<=200,'history_file_limit'
tables={r[0]:d.execute('SELECT count(*) FROM "'+r[0].replace('"','""')+'"').fetchone()[0] for r in d.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")};d.close()
records=[];total=0
for pid,season,kind in sorted(keys):
 name=f'{pid}_{season}_{kind.replace(" ","_")}.json';path=root/'.cache/nba'/name
 if not path.is_file():records.append({'name':name,'status':'missing'});continue
 raw=path.read_bytes();total+=len(raw);assert len(raw)<2*1024*1024 and total<32*1024*1024,'cache_size_limit'
 data=json.loads(raw);(out/'history'/name).write_bytes(raw)
 records.append({'name':name,'status':'copied','sha256':hashlib.sha256(raw).hexdigest(),'fetchedAt':data.get('fetchedAt'),'bytes':len(raw)})
(out/'history/manifest.json').write_text(json.dumps({'at':now.isoformat(),'source':'existing NBA cache; no refresh','records':records},indent=2))
raw=(out/'exact_shadow.sqlite3').read_bytes();release=json.loads((root/'deploy/release.json').read_text())
m={'createdAt':now.isoformat(),'source':str(source),'releaseId':release['releaseId'],'commit':release['commit'],
 'databases':{'exact_shadow.sqlite3':{'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'integrity':'ok','tables':tables}},
 'boundary':'One SQLite online backup. Cache files are individually hash-qualified and validated against capture cutoff; not a cross-file atomic snapshot.'}
(out/'manifest.json').write_text(json.dumps(m,indent=2));print(json.dumps({'path':str(out),'manifest':m}))
'''


def pull(output):
    output=Path(output).resolve()
    if not output.is_relative_to(ROOT/'reports/probability-repair'):raise ValueError('research_output_required')
    output.mkdir(parents=True)
    response=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','hoxbox','python3','-'],
                            input=REMOTE_SCRIPT,text=True,capture_output=True,check=True,timeout=60)
    remote=json.loads(response.stdout)
    if not remote['path'].startswith('/tmp/courtside-minutes-research-'):raise ValueError('invalid_remote_temporary_path')
    subprocess.run(['scp','-qr','hoxbox:'+remote['path']+'/.',str(output)],check=True,timeout=60)
    manifest=json.loads((output/'manifest.json').read_text());expected=manifest['databases']['exact_shadow.sqlite3'];path=output/'exact_shadow.sqlite3'
    if digest(path)!=expected['sha256']:raise ValueError('snapshot_hash_mismatch')
    with read(path) as db:
        if db.execute('pragma integrity_check').fetchone()[0]!='ok':raise ValueError('snapshot_integrity_failure')
        actual={r[0]:db.execute('SELECT count(*) FROM "'+r[0].replace('"','""')+'"').fetchone()[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    if actual!=expected['tables']:raise ValueError('snapshot_inventory_mismatch')
    history=json.loads((output/'history/manifest.json').read_text())
    for entry in history['records']:
        if entry['status']=='copied' and digest(output/'history'/entry['name'])!=entry['sha256']:raise ValueError('history_hash_mismatch')
    (output/'OFFHOST-VERIFIED.json').write_text(json.dumps({'status':'VERIFIED','verifiedAt':datetime.now(timezone.utc).isoformat(),
        'databases':manifest['databases'],'sourceManifest':manifest,'physicallySeparateHost':'Black-Box'},indent=2)+'\n')
    return {'path':str(output),'databaseBytes':expected['bytes'],'cacheFiles':len(history['records']),'productionModified':False}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('output');a=p.parse_args();print(json.dumps(pull(a.output),indent=2))
