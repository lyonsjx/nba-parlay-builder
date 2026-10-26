"""Record the follow-up context-listener fix separately from the deployed row audit."""
from pathlib import Path
import hashlib,json,subprocess
ROOT=Path(__file__).resolve().parents[1];BASE='c37600288f767fc8e5f80f16aa7ffb61ce1c2744'
h=lambda b:hashlib.sha256(b).hexdigest()
def update():
 paths=set(subprocess.check_output(['git','diff','--name-only',BASE],cwd=ROOT,text=True).splitlines())
 paths={p for p in paths if not p.startswith('reports/') and p!='docs/player-context-sync-source-hashes.json' and (ROOT/p).is_file()}
 frozen=json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'];assert not paths.intersection(frozen)
 mp=ROOT/'docs/courtside-influence-map.json';m=json.loads(mp.read_text())
 for obj in [m.get('protectedRuntime',{}),m.get('repositorySourceHashes',{}),*[c.get('sourceHashes',{}) for c in m['components']]]:
  for p in obj:
   if p in paths:obj[p]=h((ROOT/p).read_bytes())
 mp.write_text(json.dumps(m,indent=2)+'\n');paths.add(str(mp.relative_to(ROOT)))
 a={'baselineCommit':BASE,'scope':'Subscribe the existing Material shell to authoritative game-context updates so automatically selected matchups reveal their already-loaded markets. No additional requests, state manager or data changes.','sourceHashes':{},'priorHashes':{},'sourceReversals':{},'preservedFrozen':frozen}
 for p in sorted(paths):
  raw=(ROOT/p).read_bytes();a['sourceHashes'][p]=h(raw);old=subprocess.run(['git','show',BASE+':'+p],cwd=ROOT,capture_output=True)
  if old.returncode:continue
  a['priorHashes'][p]=h(old.stdout)
  if raw!=old.stdout:a['sourceReversals'][p]=[{'addedText':raw.decode(),'priorText':old.stdout.decode()}]
 a['preservedAuthority']={p:h((ROOT/p).read_bytes()) for p in ['points_feed.py','market_player_history.py','recommendations.py','betlog.py','web/points.js','web/market-player-row.mjs','web/points-math.mjs']}
 (ROOT/'docs/player-context-sync-source-hashes.json').write_text(json.dumps(a,indent=2)+'\n')
 print('Reviewed',len(paths),'files; all',len(frozen),'frozen artifacts preserved')
if __name__=='__main__':update()
