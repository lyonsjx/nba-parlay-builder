"""Record this local UI review without rewriting historical protection records."""
from pathlib import Path
import hashlib,json,subprocess
ROOT=Path(__file__).resolve().parents[1]
BASE='3d3adb73de9e10837a736c6a7349ca2a21b26227'
h=lambda b:hashlib.sha256(b).hexdigest()
PATHS='''.gitleaksignore docs/intelligence-integration-audit.json web/adaptive-pricing.js web/courtside-replay.html web/courtside-replay.css web/courtside-replay.js web/game-lab.js web/index.html web/interface-navigation.mjs web/md-components.css web/md-layout.css web/md-refinement.mjs web/md-shell.js web/mobile-markets.js web/player-explorer.css web/player-explorer.js web/points.js web/ux-states.mjs tests/ci-suite.json tests/test_visual_refinement.mjs tests/test_interface_navigation.mjs tests/interface_review_audit_guard.py tests/intelligence_integration_audit_guard.py tests/test_intelligence_integration_audit.py tests/player_context_sync_audit_guard.py tests/test_player_context_sync.py tests/test_interface_review_audit.py tools/interface_review_audit.py'''.split()
def update():
 frozen=json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles']
 assert not set(PATHS).intersection(frozen)
 mp=ROOT/'docs/courtside-influence-map.json';m=json.loads(mp.read_text())
 for obj in [m.get('protectedRuntime',{}),m.get('repositorySourceHashes',{}),*[c.get('sourceHashes',{}) for c in m['components']]]:
  for p in obj:
   if p in PATHS:obj[p]=h((ROOT/p).read_bytes())
 mp.write_text(json.dumps(m,indent=2)+'\n')
 a={'baselineCommit':BASE,'scope':'Local presentation and accessibility review, including preceding mobile comparison and market changes. No forecast, selection, accounting, ingestion, scheduler, settlement or deployment behavior changed. Existing historical manifests and installed intelligence instructions are preserved.','sourceHashes':{},'priorHashes':{},'sourceReversals':{},'preservedFrozen':frozen,'preservedAuthority':{}}
 for p in sorted(PATHS+['docs/courtside-influence-map.json']):
  raw=(ROOT/p).read_bytes();a['sourceHashes'][p]=h(raw)
  old=subprocess.run(['git','show',BASE+':'+p],cwd=ROOT,capture_output=True)
  if old.returncode:continue
  a['priorHashes'][p]=h(old.stdout)
  if raw!=old.stdout:a['sourceReversals'][p]=[{'addedText':raw.decode(),'priorText':old.stdout.decode()}]
 for p,want in frozen.items():assert h((ROOT/p).read_bytes())==want,p
 # Assert all tracked domain, policy, installed skill and historical audit files remain at baseline.
 tracked=subprocess.check_output(['git','ls-tree','-r','--name-only',BASE],cwd=ROOT,text=True).splitlines()
 for p in tracked:
  if p in a['sourceHashes'] or p.startswith('reports/'):continue
  if p.endswith(('.py','.mjs','.json')) or p=='AGENTS.md' or p.startswith(('.agents/','.courtside/')):
   old=subprocess.check_output(['git','show',BASE+':'+p],cwd=ROOT);actual=(ROOT/p).read_bytes();assert actual==old,p;a['preservedAuthority'][p]=h(actual)
 (ROOT/'docs/interface-review-source-hashes.json').write_text(json.dumps(a,indent=2)+'\n')
 print('Recorded',len(a['sourceHashes']),'review files;',len(frozen),'frozen and',len(a['preservedAuthority']),'authority files preserved')
if __name__=='__main__':update()
