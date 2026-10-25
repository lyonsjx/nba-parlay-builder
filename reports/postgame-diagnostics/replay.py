from pathlib import Path
import json,sys,time,sqlite3,hashlib
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from postgame_diagnostics import Diagnostics,connection
root=Path(__file__).parent/'inputs'
supplement=Path(__file__).parent/'quote-inputs.json'
if supplement.exists():
 manifest=json.loads(supplement.with_name('quote-inputs-manifest.json').read_text());assert hashlib.sha256(supplement.read_bytes()).hexdigest()==manifest['sha256']
 data=json.loads(supplement.read_text())
 for kind,name in [('pilot','shadow_forecasts.sqlite3'),('exact','exact_shadow.sqlite3')]:
  with sqlite3.connect(root/'data'/name) as db:
   db.execute('CREATE TABLE IF NOT EXISTS quotes(id TEXT PRIMARY KEY,identity TEXT NOT NULL,book TEXT NOT NULL,created_at TEXT NOT NULL,payload TEXT NOT NULL)')
   for row in data['quotes'][kind]:
    old=db.execute('SELECT payload FROM quotes WHERE id=?',(row['id'],)).fetchone();assert not old or old[0]==row['payload']
    db.execute('INSERT OR IGNORE INTO quotes(rowid,id,identity,book,created_at,payload) VALUES(?,?,?,?,?,?)',[row[k] for k in ('source_rowid','id','identity','book','created_at','payload')])
engine=Diagnostics(root);runs=[]
for n in range(30):
 r=engine.tick(batch=64,budget=15);runs.append(r)
 if not r['pending'] and not r['discoveredEvents']:break
 if not r['pending']:
  # A final discovery pass can still find the tail of a bounded event batch.
  continue
else:raise RuntimeError('Replay did not drain')
stable=engine.tick(batch=64,budget=15);assert stable['revisedRecords']==0 and stable['pending']==0; runs.append(stable)
(Path(__file__).parent/'replay-results.json').write_text(json.dumps({'runs':runs,'sourceSnapshot':json.loads((root/'snapshot.json').read_text())},indent=2)+'\n')
summary=json.loads((root/'web/postgame-data/summary.json').read_text());print(json.dumps({k:{a:v[a] for a in ('tickets','settledTickets','wins','losses','nearMissOne','nearMissTwo','distinctGameDates','quality')} for k,v in summary['kinds'].items()},indent=2))
# Examples are search targets only; every value below comes from real records.
wanted=['Jabari Smith','Lauri Markkanen','Desmond Bane','Anthony Edwards','Mikal Bridges','Payton Pritchard','Sam Hauser'];found=[]
with connection(engine.path) as db:
 for row in db.execute("SELECT payload FROM pg_latest WHERE kind='wager'"):
  t=json.loads(row[0])
  if t['archived']:continue
  matches=[l for l in t['legs'] if any(n.lower() in l['name'].lower() for n in wanted)]
  if matches:found.append({'sourceWagerId':t['sourceId'],'game':t['gameLabel'],'NBAOutcome':t['outcome'],'legsHit':t['wonLegs'],'legCount':t['legCount'],'recordedFinancialStatus':t['storedSettlementStatus'],'confirmedPayout':t['confirmedPayout'],'matches':matches})
(Path(__file__).parent/'example-reconciliation.json').write_text(json.dumps(found,indent=2)+'\n')
print('Reconciled examples:',len(found),'real wager records. Post-drain revisions:',runs[-1]['revisedRecords'])
