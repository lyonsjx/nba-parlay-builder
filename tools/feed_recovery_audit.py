"""Record exact feed recovery changes without replacing historical evidence."""
from pathlib import Path
import hashlib,json,subprocess
ROOT=Path(__file__).resolve().parents[1]
BASE='3d3f44593f8d291dd7fa3d3f31a610913f5373bb'
PATHS='.gitleaksignore fanline_feed.py research_scheduler.py web/ux-states.mjs tests/test_fanline_feed.py tests/test_scheduler_recovery.py tests/ci-suite.json tests/test_ux_intelligence.mjs tests/test_insights.py tests/test_postgame.py tests/feed_recovery_audit_guard.py tests/interface_review_audit_guard.py tests/test_interface_review_audit.py tools/feed_recovery_audit.py'.split()
def digest(raw):return hashlib.sha256(raw).hexdigest()
def update():
 frozen=json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles']
 assert not set(PATHS)&set(frozen)
 mapping=ROOT/'docs/courtside-influence-map.json';value=json.loads(mapping.read_text())
 for hashes in [value.get('protectedRuntime',{}),value.get('repositorySourceHashes',{}),*[c.get('sourceHashes',{}) for c in value['components']]]:
  for path in hashes:
   if path in PATHS:hashes[path]=digest((ROOT/path).read_bytes())
 mapping.write_text(json.dumps(value,indent=2)+'\n')
 audit={'baselineCommit':BASE,'scope':'Conservative FanDuel sequence-reset recovery with persisted source-time boundary and saved-board preservation; omit duplicate error details; keep scheduler retries alive when diagnostic writes or settings reads fail. Lease fencing and collection rules are unchanged. No settlement, forecast, model, bet365 or selection-policy changes.','sourceHashes':{},'priorHashes':{},'sourceReversals':{},'preservedFrozen':frozen}
 for path in sorted(PATHS+['docs/courtside-influence-map.json']):
  raw=(ROOT/path).read_bytes();audit['sourceHashes'][path]=digest(raw)
  old=subprocess.run(['git','show',BASE+':'+path],cwd=ROOT,capture_output=True)
  if old.returncode:continue
  audit['priorHashes'][path]=digest(old.stdout)
  if raw!=old.stdout:audit['sourceReversals'][path]=[{'addedText':raw.decode(),'priorText':old.stdout.decode()}]
 for path,want in frozen.items():assert digest((ROOT/path).read_bytes())==want,path
 (ROOT/'docs/feed-recovery-source-hashes.json').write_text(json.dumps(audit,indent=2)+'\n')
 print('Recorded',len(audit['sourceHashes']),'source files and verified',len(frozen),'frozen artifacts')
if __name__=='__main__':update()
