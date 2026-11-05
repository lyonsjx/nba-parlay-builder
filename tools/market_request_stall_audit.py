"""Record the bounded-market-read delta without altering prior evidence."""
from pathlib import Path
import hashlib
import difflib
import json
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BASE = '4ee9648a9c10352414051ee9ccca220161e647c9'
PATHS = ('market_snapshot_reader.py', 'server.py', 'parlay_service.py',
         'automatic_parlay.py', 'selected_game_lab.py',
         'tests/test_selected_game_lab.py', 'tests/test_workflow_recovery.py',
         'tests/mobile_navigation_audit_guard.py', 'tests/test_connected_research_audit.py',
         'tests/market_request_stall_audit_guard.py', 'tests/test_market_request_stall_audit.py',
         'tests/ci-suite.json', 'docs/courtside-influence-map.json',
         'docs/market-request-stall-review.md', 'tools/market_request_stall_audit.py')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def reversals(old, new):
    before, after = old.splitlines(keepends=True), new.splitlines(keepends=True)
    matcher = difflib.SequenceMatcher(a=before, b=after, autojunk=False)
    for context in (3, 6, 12, max(len(before), len(after))):
        patches = []
        for group in matcher.get_grouped_opcodes(context):
            patches.append({'addedText': ''.join(after[group[0][3]:group[-1][4]]),
                            'priorText': ''.join(before[group[0][1]:group[-1][2]])})
        if any(not p['addedText'] or new.count(p['addedText']) != 1 for p in patches):
            continue
        restored = new
        for patch in patches:
            assert restored.count(patch['addedText']) == 1
            restored = restored.replace(patch['addedText'], patch['priorText'], 1)
        assert restored == old
        return patches
    raise AssertionError('Could not isolate the exact source delta')


def update():
    previous = json.loads((ROOT / 'docs/mobile-navigation-source-hashes.json').read_text())
    audit = {'baselineCommit': BASE,
             'scope': 'Run-indexed cached market reads and selected-game payload scope only; unchanged probability, selection, freshness, provider, scheduler and settlement policies.',
             'sourceHashes': {}, 'priorHashes': {}, 'sourceReversals': {},
             'preservedFrozen': previous['preservedFrozen'],
             'preservedAuthorities': {p: h for p, h in previous['preservedAuthorities'].items() if p not in PATHS},
             'preservedHistoricalAudits': {str(p.relative_to(ROOT)): sha(p.read_bytes())
                 for p in sorted((ROOT / 'docs').glob('*source-hashes.json'))
                 if p.name != 'market-request-stall-source-hashes.json'}}
    for name in PATHS:
        new = (ROOT / name).read_bytes()
        audit['sourceHashes'][name] = sha(new)
        old = subprocess.run(['git', 'show', BASE + ':' + name], cwd=ROOT, capture_output=True)
        if old.returncode or old.stdout == new:
            continue
        audit['priorHashes'][name] = sha(old.stdout)
        audit['sourceReversals'][name] = reversals(old.stdout.decode(), new.decode())
    for name, expected in {**audit['preservedFrozen'], **audit['preservedAuthorities']}.items():
        assert sha((ROOT / name).read_bytes()) == expected, name
    (ROOT / 'docs/market-request-stall-source-hashes.json').write_text(json.dumps(audit, indent=2) + '\n')
    print(json.dumps({'reviewedFiles': len(PATHS), 'preservedFrozen': len(audit['preservedFrozen']),
                      'historicalAudits': len(audit['preservedHistoricalAudits'])}))


if __name__ == '__main__':
    update()
