from pathlib import Path
import sqlite3,json
backup=Path('/home/lyonsjx/backups/courtside/daily-20261024T182909.942380Z');out={}
for kind,name in [('pilot','shadow_forecasts.sqlite3'),('exact','exact_shadow.sqlite3')]:
 with sqlite3.connect((backup/name).as_uri()+'?mode=ro',uri=True) as db:
  db.row_factory=sqlite3.Row;out[kind]=[dict(r) for r in db.execute('SELECT rowid AS source_rowid,* FROM quotes ORDER BY rowid')]
print(json.dumps({'backup':str(backup),'quotes':out}))
