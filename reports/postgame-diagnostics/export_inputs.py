"""Offline diagnostic inputs from a verified backup; never edits live databases."""
from pathlib import Path
import sqlite3,json,tarfile,hashlib,shutil,sys
root=Path('/home/lyonsjx/apps/courtside');backup=Path(sys.argv[1]);out=Path(sys.argv[2]);out.mkdir(parents=True,exist_ok=False);(out/'data').mkdir();(out/'.cache/nba').mkdir(parents=True);counts={}
keep=('schemaVersion','identity','book','slate','predictedAt','capturedAt','eligible','settings','legs','pilot','models','independence','dependency','payout','codeHashes','cohort','cohortId','baseline','challenger','selection')
for name in ('bets.sqlite3','shadow_forecasts.sqlite3','exact_shadow.sqlite3','forecasts.sqlite3','sgp_compatibility.sqlite3'):
 src=backup/name;db=sqlite3.connect(src.as_uri()+'?mode=ro',uri=True);db.row_factory=sqlite3.Row;dest=sqlite3.connect(out/'data'/name)
 try:
  tables=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
  wanted=['bets','bet_events'] if name=='bets.sqlite3' else ['forecasts'] if name=='forecasts.sqlite3' else ['observations'] if name=='sgp_compatibility.sqlite3' else ['forecasts','pilot_commits','settlement_events','final_games','quotes']
  counts[name]={}
  for table in wanted:
   if table not in tables:continue
   dest.execute(db.execute("SELECT sql FROM sqlite_master WHERE name=?",(table,)).fetchone()[0]);original=db.execute('SELECT count(*) FROM '+table).fetchone()[0]
   sql='SELECT rowid AS source_rowid,* FROM '+table
   if name=='forecasts.sqlite3':sql='''SELECT * FROM (SELECT rowid AS source_rowid,*,row_number() OVER (PARTITION BY book,game_id,player_id,metric,threshold,model_version ORDER BY recorded_at,id) AS pick FROM forecasts) WHERE pick=1'''
   columns=[r[1] for r in db.execute('PRAGMA table_info('+table+')')];n=0
   for raw in db.execute(sql):
    r=dict(raw)
    if name in ('shadow_forecasts.sqlite3','exact_shadow.sqlite3') and table=='forecasts':
     p=json.loads(r['payload']);p={k:p[k] for k in keep if k in p}
     if 'models' in p:p['models']={k:{a:b for a,b in v.items() if a not in ('featureVector','featureNames','modelLegs')} for k,v in p['models'].items()}
     r['payload']=json.dumps(p,separators=(',',':'))
    dest.execute('INSERT INTO '+table+'(rowid,'+','.join(columns)+') VALUES('+','.join('?' for _ in range(len(columns)+1))+')',[r['source_rowid']]+[r[k] for k in columns]);n+=1
   counts[name][table]={'originalRows':original,'exportedRows':n}
  dest.commit();assert dest.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
 finally:dest.close();db.close()
for pattern in ('bet_result_*.json','schedule_*.json','tonight_*.json'):
 for p in (root/'.cache/nba').glob(pattern):shutil.copy2(p,out/'.cache/nba'/p.name)
manifest=json.loads((backup/'manifest.json').read_text());meta={'backup':str(backup),'backupCreatedAt':manifest['createdAt'],'verifiedDatabases':manifest['databases'],'exportCounts':counts,'note':'Immutable backup input. Bulky fitted feature vectors omitted; raw source backup retained. Individual snapshots deduplicated outcome-blind to earliest contract/model capture for offline research. Live ingestion never rewrites or prunes sources.'};(out/'snapshot.json').write_text(json.dumps(meta,indent=2)+'\n')
archive=out.with_suffix('.tar.gz')
with tarfile.open(archive,'w:gz') as tar:tar.add(out,arcname='inputs')
print(json.dumps({'archive':str(archive),'bytes':archive.stat().st_size,'sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'counts':counts,'cacheFiles':len(list((out/'.cache/nba').glob('*.json')))}))
