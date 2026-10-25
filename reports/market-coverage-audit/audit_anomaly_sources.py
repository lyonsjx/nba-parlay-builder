"""Read-only source interpretation; never rewrites existing diagnostic payloads."""
from pathlib import Path
import sqlite3,json,gzip
p=Path('/home/lyonsjx/apps/courtside/data/market_coverage.sqlite3');out=[]
with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True) as db:
 for raw,profile,blob in db.execute('SELECT a.payload,s.profile,s.raw_gzip FROM anomalies a JOIN snapshots s ON s.id=a.current_id ORDER BY a.at'):
  a=json.loads(raw);s=json.loads(profile);rs=json.loads(gzip.decompress(blob));out.append({'id':a['id'],'book':a['book'],'gameId':a['gameId'],'metric':a['metric'],'sourceAt':s.get('sourceAt'),'reasons':a['reasons'],'rawRecords':len(rs),'providerMarkedInactive':sum(r.get('active') is False for r in rs),'providerMarkedActive':sum(r.get('active') is True for r in rs),'droppedPlayerNames':a['droppedNames'],'recordedDiagnosticLabel':a['withdrawalStatus'],'interpretation':'Explicit inactive records observed; suspension does not establish permanent withdrawal' if rs and all(r.get('active') is False for r in rs) else 'Availability/age/phase change; intentional provider withdrawal unverified'})
print(json.dumps(out))
