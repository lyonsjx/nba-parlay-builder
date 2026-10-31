"""Record this presentation-only repair without rewriting historical manifests."""
from pathlib import Path
import hashlib
import json
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BASE = '185581aa5c78116f683cfcbf6a4d10462c0efc52'
PATHS = (
    'web/md-layout.css', 'web/md-shell.js', 'web/startup-assets.json',
    'docs/mobile-navigation-review.md',
    'tests/connected-research.browser.cjs', 'tests/connected_research_audit_guard.py',
    'tests/mobile_navigation_audit_guard.py', 'tests/test_connected_research_audit.py',
    'tools/mobile_navigation_audit.py',
)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def update():
    previous = json.loads((ROOT / 'docs/connected-research-source-hashes.json').read_text())
    historical = sorted((ROOT / 'docs').glob('*source-hashes.json'))
    historical = [p for p in historical if p.name != 'mobile-navigation-source-hashes.json']
    audit = {'baselineCommit': BASE,
             'scope': 'Three equal mobile destinations, visible-viewport docking, safe-area clearance and viewport restoration. No models, feeds, selections, accounting, scheduler or settlement changes.',
             'sourceHashes': {}, 'priorHashes': {}, 'sourceReversals': {},
             'preservedFrozen': previous['preservedFrozen'],
             'preservedAuthorities': previous['preservedAuthorities'],
             'preservedHistoricalAudits': {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in historical}}
    for name in PATHS:
        new = (ROOT / name).read_bytes()
        audit['sourceHashes'][name] = sha(new)
        prior = subprocess.run(['git', 'show', BASE + ':' + name], cwd=ROOT, capture_output=True)
        if prior.returncode:
            continue
        assert prior.stdout != new, name
        audit['priorHashes'][name] = sha(prior.stdout)
        audit['sourceReversals'][name] = [{'addedText': new.decode(), 'priorText': prior.stdout.decode()}]
    for name, expected in {**audit['preservedFrozen'], **audit['preservedAuthorities']}.items():
        assert sha((ROOT / name).read_bytes()) == expected, name
    (ROOT / 'docs/mobile-navigation-source-hashes.json').write_text(json.dumps(audit, indent=2) + '\n')
    print(json.dumps({'reviewedFiles': len(PATHS), 'preservedFrozen': len(audit['preservedFrozen']),
                      'preservedAuthorities': len(audit['preservedAuthorities']), 'historicalAudits': len(historical)}))


if __name__ == '__main__':
    update()
