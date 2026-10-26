"""Version the approved display delta without rewriting historical protections."""
from pathlib import Path
import hashlib,json,subprocess
ROOT=Path(__file__).resolve().parents[1];BASE='4933fb4cb97d18759bbd20946eab50125b876a6a'
h=lambda raw:hashlib.sha256(raw).hexdigest()
def update():
 paths=set(subprocess.check_output(['git','diff','--name-only',BASE],cwd=ROOT,text=True).splitlines())
 paths={p for p in paths if not p.startswith('reports/') and p!='docs/compact-player-rows-source-hashes.json' and (ROOT/p).is_file()}
 frozen=json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'];assert not paths.intersection(frozen)
 mpath=ROOT/'docs/courtside-influence-map.json';m=json.loads(mpath.read_text())
 for obj in [m.get('protectedRuntime',{}),m.get('repositorySourceHashes',{}),*[c.get('sourceHashes',{}) for c in m['components']]]:
  for p in obj:
   if p in paths:obj[p]=h((ROOT/p).read_bytes())
 mpath.write_text(json.dumps(m,indent=2)+'\n');paths.add(str(mpath.relative_to(ROOT)))
 a={'baselineCommit':BASE,'scope':'Approved compact player-market identity rows and last-five current-season appearance display. Reuses already-loaded history; no extra provider calls, probability or price changes. Full evidence and research remain accessible by tapping the player. Bet-log preview is not implemented.','sourceHashes':{},'priorHashes':{},'sourceReversals':{},'preservedFrozen':frozen}
 for p in sorted(paths):
  new=(ROOT/p).read_bytes();a['sourceHashes'][p]=h(new);old=subprocess.run(['git','show',BASE+':'+p],cwd=ROOT,capture_output=True)
  if old.returncode:continue
  a['priorHashes'][p]=h(old.stdout)
  if new!=old.stdout:a['sourceReversals'][p]=[{'addedText':new.decode(),'priorText':old.stdout.decode()}]
 a['preservedAuthority']={p:h((ROOT/p).read_bytes()) for p in ['points.py','recommendations.py','bet_accounting.py','betlog.py','reconciliation.py','daily_briefing.py','web/points-math.mjs','web/automatic-optimizer.mjs','web/bet-log.js']}
 for p,want in frozen.items():assert h((ROOT/p).read_bytes())==want,p
 (ROOT/'docs/compact-player-rows-source-hashes.json').write_text(json.dumps(a,indent=2)+'\n')
 print('Reviewed',len(a['sourceHashes']),'files; preserved',len(frozen),'frozen files')
if __name__=='__main__':update()
