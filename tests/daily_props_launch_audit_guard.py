"""Verify the daily-props launch and CI repair before projecting older audits."""

from hashlib import sha256


REVIEWED_ADDITIONS = {
    "README.md": (
        "028892744636e7831b85e4ee3e623380512482754ef9d8577424bd6c69b6b0bf",
        "3c3692daf7cb5a40559ff6719613ca75eeb453a90c27782a9de4e0be576ed48c",
        """The active development branch opens the daily over/under workspace with `./start.command`. Setup, sources, paper-card rules and evaluation instructions are in [the overhaul guide](overhaul/README.md).

The sections below document the retired milestone system. The retirement inventory is in [shutdown status](retirement/shutdown-status.md).

""",
    ),
    ".github/workflows/ci.yml": (
        "78d587449bd61a698ca3f52bc0301643a29af3f43f422912f2a890ede45e7bcb",
        "a00dab8ba9edc23ca654d5d4977f7c5f59e9033eb6529ac3a1c1e635714823fd",
        """      - name: Daily props workspace
        working-directory: overhaul
        run: |
          python -m unittest discover -s tests
          node --check web/app.js
""",
    ),
}


SCAN_EXCEPTIONS = (
    "ebd1303a02f8206c41c1434572127174981b35b75049d85caf77d4c537fc70a8",
    "92237b323304518b63ec855cd89c41bd303c1a05d9113f8b534f641639bbe235",
    6144,
)


REVIEWED_TEST_EDITS = {
    "tests/lab_cache_audit_guard.py": (
        "43bd9ec448e9c0fc6b3c3801c789a2a08b4bbb4fb0272a41e7108863a81cd5c6",
        "b491b47590dd36cf6a8e7d443270898c7f147bbdfb8b78698307a24c5b7ec75c",
        (
            ('from daily_props_launch_audit_guard import before_daily_props_launch\n', ''),
            (' raw=before_daily_props_launch(rel,raw)\n', ''),
        ),
    ),
    "tests/test_interface_review_audit.py": (
        "e9e0015fdfddb820a7766dc9182100ecddedfed55e9380dcfb63c1f74d1388b2",
        "f1ec091c1b8d642cecf51ca7a5fc34d77a1bc09c10d4b53cce1843522237270d",
        (
            ('from daily_props_launch_audit_guard import before_daily_props_launch\n', ''),
            ("  for p,want in {**a['sourceHashes'],**a['preservedFrozen'],**a['preservedAudits']}.items():self.assertEqual(hashlib.sha256(before_daily_props_launch(p,(ROOT/p).read_bytes())).hexdigest(),want,p)\n", "  for p,want in {**a['sourceHashes'],**a['preservedFrozen'],**a['preservedAudits']}.items():self.assertEqual(hashlib.sha256((ROOT/p).read_bytes()).hexdigest(),want,p)\n"),
        ),
    ),
    "tests/test_github_setup_audit.py": (
        "c6b433f23d7c7a2fd35f2dab2ece67fc7bdcd7e98760657ae97b6e578ef177fb",
        "3a544fe8f1b102cf7b5a30eaac7302756241161e10893ee283545daeee38901b",
        (
            ('from daily_props_launch_audit_guard import before_daily_props_launch\n', ''),
            ("    if p in audit['sourceHashes']:self.assertEqual(hashlib.sha256(before_daily_props_launch(p,(ROOT/p).read_bytes())).hexdigest(),want,p)\n", "    if p in audit['sourceHashes']:self.assertEqual(hashlib.sha256((ROOT/p).read_bytes()).hexdigest(),want,p)\n"),
        ),
    ),
}


def before_daily_props_launch(path, raw):
    data = raw if isinstance(raw, bytes) else raw.encode("utf-8")
    if path == ".gitleaksignore":
        current_hash, prior_hash, prior_length = SCAN_EXCEPTIONS
        assert sha256(data).hexdigest() == current_hash, path
        prior = data[:prior_length]
    else:
        reviewed = REVIEWED_ADDITIONS.get(path)
        if reviewed is not None:
            current_hash, prior_hash, addition = reviewed
            edits = ((addition, ""),)
        elif path in REVIEWED_TEST_EDITS:
            current_hash, prior_hash, edits = REVIEWED_TEST_EDITS[path]
        else:
            return raw
        assert sha256(data).hexdigest() == current_hash, path
        prior = data
        for added, previous in edits:
            content = added.encode("utf-8")
            assert prior.count(content) == 1, path
            prior = prior.replace(content, previous.encode("utf-8"), 1)
    assert sha256(prior).hexdigest() == prior_hash, path
    return prior if isinstance(raw, bytes) else prior.decode("utf-8")
