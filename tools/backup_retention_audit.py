"""Record exact two-generation retention changes; preserve prior audit files."""
from pathlib import Path
import hashlib
import json
import subprocess
from market_request_stall_audit import reversals

ROOT = Path(__file__).resolve().parents[1]
BASE = 'a19a7a89e51a18a5ffe75a9b6034ed3781b03d6d'
PATHS = ('AGENTS.md', 'README.md', 'ops/pull_backups.py',
         'ops/backup_retention.py', 'ops/run_backup.py', 'ops/courtside-backup.service',
         'tests/test_backup_retention.py', 'tests/ci-suite.json',
         'tests/backup_retention_audit_guard.py', 'tests/market_request_stall_audit_guard.py',
         'tests/intelligence_integration_audit_guard.py',
         'tests/test_market_request_stall_audit.py', 'tests/test_intelligence_integration_audit.py',
         'docs/courtside-influence-map.json', 'tools/backup_retention_audit.py')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def update():
    path = ROOT / 'docs/courtside-influence-map.json'
    influence = json.loads(path.read_text())
    for obj in [influence.get('protectedRuntime', {}), influence.get('repositorySourceHashes', {}),
                *[c.get('sourceHashes', {}) for c in influence['components']]]:
        for name in obj:
            if name in PATHS and name != str(path.relative_to(ROOT)):
                obj[name] = sha((ROOT / name).read_bytes())
    path.write_text(json.dumps(influence, indent=2) + '\n')
    audit = {'baselineCommit': BASE, 'scope': 'Two newest verified backup generations per machine; bounded transfers and disk preflight. No application data, models, forecasts, settlement or odds changes.',
             'sourceHashes': {}, 'priorHashes': {}, 'sourceReversals': {},
             'preservedFrozen': json.loads((ROOT / 'deploy/artifacts.json').read_text())['frozenFiles'],
             'preservedHistoricalAudits': {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in sorted((ROOT / 'docs').glob('*source-hashes.json')) if p.name != 'backup-retention-source-hashes.json'}}
    for name in PATHS:
        raw = (ROOT / name).read_bytes()
        audit['sourceHashes'][name] = sha(raw)
        old = subprocess.run(['git', 'show', BASE + ':' + name], cwd=ROOT, capture_output=True)
        if old.returncode == 0 and old.stdout != raw:
            audit['priorHashes'][name] = sha(old.stdout)
            audit['sourceReversals'][name] = reversals(old.stdout.decode(), raw.decode())
    for name, expected in audit['preservedFrozen'].items():
        assert sha((ROOT / name).read_bytes()) == expected, name
    (ROOT / 'docs/backup-retention-source-hashes.json').write_text(json.dumps(audit, indent=2) + '\n')


if __name__ == '__main__':
    update()
