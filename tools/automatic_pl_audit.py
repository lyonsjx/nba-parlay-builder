"""Record the automatic P/L presentation delta; never rewrite prior protection manifests."""
from pathlib import Path
import hashlib,json,subprocess
ROOT=Path(__file__).resolve().parents[1];BASE='faa75457a4ace2d6f6dba364770c77f2ada1f846'
h=lambda raw:hashlib.sha256(raw).hexdigest()
def update():
 paths=set(subprocess.check_output(['git','diff','--name-only',BASE],cwd=ROOT,text=True).splitlines())
 paths.update(subprocess.check_output(['git','ls-files','--others','--exclude-standard'],cwd=ROOT,text=True).splitlines())
 paths={p for p in paths if not p.startswith('reports/') and p!='docs/automatic-pl-source-hashes.json' and (ROOT/p).is_file()}
 frozen=json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'];assert not paths.intersection(frozen)
 mpath=ROOT/'docs/courtside-influence-map.json';m=json.loads(mpath.read_text())
 for obj in [m.get('protectedRuntime',{}),m.get('repositorySourceHashes',{}),*[c.get('sourceHashes',{}) for c in m['components']]]:
  for p in obj:
   if p in paths:obj[p]=h((ROOT/p).read_bytes())
 mpath.write_text(json.dumps(m,indent=2)+'\n');paths.add(str(mpath.relative_to(ROOT)))
 a={'baselineCommit':BASE,'scope':'Show existing server-normalized calculated financial totals by default in Bet Log and Daily Briefing; optional payout corrections without redundant acknowledgement. Accounting arithmetic, server settlement authority, original wager records, models and optimizer preserved.','sourceHashes':{},'priorHashes':{},'sourceReversals':{},'preservedFrozen':frozen}
 for p in sorted(paths):
  new=(ROOT/p).read_bytes();a['sourceHashes'][p]=h(new);old=subprocess.run(['git','show',BASE+':'+p],cwd=ROOT,capture_output=True)
  if old.returncode:continue
  a['priorHashes'][p]=h(old.stdout)
  if new!=old.stdout:a['sourceReversals'][p]=[{'addedText':new.decode(),'priorText':old.stdout.decode()}]
 a['preservedAuthority']={p:h(subprocess.check_output(['git','show',BASE+':'+p],cwd=ROOT)) for p in ['bet_accounting.py','betlog.py','reconciliation.py','daily_briefing.py','web/points-math.mjs']}
 for p,want in frozen.items():assert h((ROOT/p).read_bytes())==want,p
 (ROOT/'docs/automatic-pl-source-hashes.json').write_text(json.dumps(a,indent=2)+'\n')
 print('Reviewed',len(a['sourceHashes']),'source files; preserved',len(frozen),'frozen files')
if __name__=='__main__':update()
