"""Existing full Python runner plus a read-only artifact dependency inventory."""
from pathlib import Path
import atexit,json,runpy,sys
ROOT=Path(__file__).resolve().parents[1];reads=set()
def audit(event,args):
 if event not in ('open','sqlite3.connect') or not isinstance(args[0],str):return
 name=args[0]
 if event=='sqlite3.connect':name=name.removeprefix('file:').split('?')[0]
 path=Path(name);path=(path if path.is_absolute() else Path.cwd()/path).resolve()
 try:rel=path.relative_to(ROOT)
 except ValueError:return
 if rel.parts and rel.parts[0]=='reports' and (event=='sqlite3.connect' or args[1] in ('r','rb')):reads.add(str(rel))
def save():
 p=ROOT/'.deploy-state/research-reads.json';p.parent.mkdir(exist_ok=True);p.write_text(json.dumps(sorted(reads),indent=2)+'\n')
sys.addaudithook(audit);atexit.register(save)
runpy.run_path(str(ROOT/'reports/mobile-market-redesign/run_python_tests.py'),run_name='__main__')
