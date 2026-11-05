"""Deletion and failure boundaries for the two-copy operational policy."""
import fcntl
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'ops'))
import backup_retention as retention
import run_backup as producer


class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'backups'
        self.root.mkdir()

    def generation(self, day, receipt=True):
        name = f'daily-202601{day:02d}T000000.000000Z'
        path = self.root / name
        path.mkdir()
        created = f'2026-01-{day:02d}T00:00:00+00:00'
        manifest = {'createdAt': created, 'databases': {}, 'files': {}}
        results = {}
        for name in retention.CORE:
            with sqlite3.connect(path / name) as db:
                db.execute('CREATE TABLE example(id INTEGER)')
                db.execute('INSERT INTO example VALUES(1)')
            record = {'integrity': 'ok', 'tables': {'example': 1}}
            manifest['databases'][name] = record
            results[name] = {**record, 'sha256': hashlib.sha256((path / name).read_bytes()).hexdigest()}
        (path / 'manifest.json').write_text(json.dumps(manifest))
        (path / 'COMPLETE').write_text('Verified by native backup')
        if receipt:
            (path / 'OFFHOST-VERIFIED.json').write_text(json.dumps({'status': 'VERIFIED', 'generation': path.name, 'createdAt': created, 'verifiedAt': created, 'databases': results}))
        return path

    def test_only_two_newest_verified_remain_and_other_files_survive(self):
        paths = [self.generation(day) for day in (1, 2, 3)]
        unrelated = self.root / 'audit.json'
        unrelated.write_text('preserve')
        result = retention.rotate(self.root, offhost=True)
        self.assertEqual(result['kept'], [p.name for p in paths[1:]])
        self.assertFalse(paths[0].exists())
        self.assertTrue(unrelated.exists())

    def test_unverified_newer_copy_never_displaces_verified_backups(self):
        old = [self.generation(day) for day in (1, 2)]
        self.generation(3, receipt=False)
        self.assertEqual(retention.rotate(self.root, offhost=True)['removed'], [])
        self.assertTrue(all(p.exists() for p in old))

    def test_missing_database_and_mismatched_receipt_are_not_verified(self):
        path = self.generation(1)
        (path / 'bets.sqlite3').unlink()
        self.assertFalse(retention.verified(path, True))
        other = self.generation(2)
        receipt = json.loads((other / 'OFFHOST-VERIFIED.json').read_text())
        receipt['databases']['bets.sqlite3']['tables'] = {'example': 99}
        (other / 'OFFHOST-VERIFIED.json').write_text(json.dumps(receipt))
        self.assertFalse(retention.verified(other, True))

    def test_path_traversal_and_wrong_generation_time_are_rejected(self):
        path = self.generation(1)
        manifest = json.loads((path / 'manifest.json').read_text())
        manifest['databases']['../live.sqlite3'] = {'integrity': 'ok', 'tables': {}}
        (path / 'manifest.json').write_text(json.dumps(manifest))
        self.assertFalse(retention.verified(path))
        del manifest['databases']['../live.sqlite3']
        manifest['createdAt'] = '2020-01-01T00:00:00+00:00'
        (path / 'manifest.json').write_text(json.dumps(manifest))
        self.assertFalse(retention.verified(path))

    def test_symlink_generation_blocks_rotation_without_touching_target(self):
        older = self.generation(1)
        self.generation(2)
        outside = Path(self.temp.name) / 'live'
        outside.mkdir()
        (outside / 'important').write_text('preserve')
        (self.root / 'daily-20260103T000000.000000Z').symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            retention.rotate(self.root)
        self.assertTrue(older.exists())
        self.assertEqual((outside / 'important').read_text(), 'preserve')

    def test_abandoned_transfers_removed_but_current_and_unknown_paths_kept(self):
        abandoned = self.root / '.incoming-daily-20260101T000000.000000Z'
        current = self.root / '.incoming-daily-20260102T000000.000000Z'
        unrelated = self.root / '.user-research'
        for path in (abandoned, current, unrelated):
            path.mkdir()
        retention.clean_transfers(self.root, preserve={current.name})
        self.assertFalse(abandoned.exists())
        self.assertTrue(current.exists())
        self.assertTrue(unrelated.exists())

    def test_scratch_cleanup_preserves_database_and_receipt(self):
        path = self.generation(1)
        (path / '.shadow_forecasts.sqlite3.ABC123').write_text('partial')
        (path / '.rsync-partial').mkdir()
        (path / '.rsync-partial' / 'partial').write_text('partial')
        retention.clean_transfer_files(path)
        self.assertTrue(retention.verified(path, True))
        self.assertFalse((path / '.rsync-partial').exists())
        self.assertFalse((path / '.shadow_forecasts.sqlite3.ABC123').exists())

    def test_producer_success_rotates_after_verification(self):
        old = [self.generation(day) for day in (1, 2)]
        def runner(*args, **kwargs):
            new = self.generation(3, receipt=False)
            return types.SimpleNamespace(stdout=json.dumps({'status': 'VERIFIED', 'path': str(new)}))
        result = producer.run_backup(old[1], self.root, 'unused', runner)
        self.assertEqual(len(result['kept']), 2)
        self.assertFalse(old[0].exists())
        self.assertTrue(old[1].exists())

    def test_failed_backup_cleans_own_partial_and_preserves_existing_copies(self):
        old = [self.generation(day) for day in (1, 2)]
        partial = self.root / 'daily-20260103T000000.000000Z'
        def runner(*args, **kwargs):
            partial.mkdir()
            (partial / 'bets.sqlite3').write_bytes(b'partial')
            raise subprocess.CalledProcessError(1, ['native'])
        with self.assertRaises(subprocess.CalledProcessError):
            producer.run_backup(old[1], self.root, 'unused', runner)
        self.assertTrue(all(p.exists() for p in old))
        self.assertFalse(partial.exists())

    def test_low_disk_does_not_start_backup_or_delete_good_generations(self):
        old = [self.generation(day) for day in (1, 2)]
        with patch.object(producer.shutil, 'disk_usage', return_value=types.SimpleNamespace(free=0)):
            with self.assertRaises(RuntimeError):
                producer.run_backup(old[1], self.root, 'unused', lambda *a, **kw: self.fail('must not run'))
        self.assertTrue(all(p.exists() for p in old))

    def test_concurrent_producer_is_refused(self):
        source = self.generation(1)
        with (self.root / '.backup.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):
                producer.run_backup(source, self.root, 'unused', lambda *a, **kw: self.fail('must not run'))

    def test_crashed_partial_removed_only_when_two_verified_copies_exist(self):
        self.generation(1)
        partial = self.root / 'daily-20260103T000000.000000Z'
        partial.mkdir()
        retention.clean_incomplete(self.root)
        self.assertTrue(partial.exists())
        self.generation(2)
        retention.clean_incomplete(self.root)
        self.assertFalse(partial.exists())

    def test_exact_retention_delta_and_historical_evidence(self):
        from backup_retention_audit_guard import before_backup_retention
        root = Path(__file__).resolve().parents[1]
        audit = json.loads((root / 'docs/backup-retention-source-hashes.json').read_text())
        for name, expected in {**audit['sourceHashes'], **audit['preservedFrozen'], **audit['preservedHistoricalAudits']}.items():
            self.assertEqual(hashlib.sha256((root / name).read_bytes()).hexdigest(), expected, name)
        for name, expected in audit['priorHashes'].items():
            raw = (root / name).read_bytes()
            self.assertEqual(hashlib.sha256(before_backup_retention(name, raw)).hexdigest(), expected)
            with self.assertRaises(AssertionError):
                before_backup_retention(name, raw + b'\n# unrelated drift')


if __name__ == '__main__':
    unittest.main()
