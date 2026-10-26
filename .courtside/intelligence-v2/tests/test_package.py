"""Behavioral fixtures use only temporary repositories; run with python3 -B."""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import install
import validate_package

spec = importlib.util.spec_from_file_location("synthetic_checks", ROOT / "examples/synthetic_checks.py")
synthetic = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = synthetic
spec.loader.exec_module(synthetic)


def snapshot(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): ("dir" if p.is_dir() else p.read_bytes())
            for p in sorted(root.rglob("*")) if not p.is_symlink()}


class InstallerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="courtside-fixture-")
        self.addCleanup(self.temp.cleanup)
        self.target = Path(self.temp.name).resolve() / "repository with spaces"
        self.target.mkdir()
        self.original = b"# Existing policy\r\n\r\nKeep custom commands.\r\nPreserve this exact tail"
        (self.target / "AGENTS.md").write_bytes(self.original)
        (self.target / "app.txt").write_bytes(b"application sentinel\x00unchanged")

    def test_preview_has_no_mutations(self):
        before = snapshot(self.target)
        plan = install.make_plan(ROOT, self.target)
        self.assertEqual(len(plan["create"]), 9)
        self.assertEqual(snapshot(self.target), before)
        self.assertTrue(plan["new"].startswith(self.original))

    def test_cli_preview_is_read_only(self):
        before = snapshot(self.target)
        result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/install.py"),
                                 "--target", str(self.target)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"mode": "PREVIEW"', result.stdout)
        self.assertEqual(snapshot(self.target), before)

    def test_apply_preserves_original_backup_mode_and_application(self):
        os.chmod(self.target / "AGENTS.md", 0o640)
        plan = install.make_plan(ROOT, self.target)
        result = install.apply_plan(plan)
        self.assertEqual(result["status"], "INSTALLED")
        current = (self.target / "AGENTS.md").read_bytes()
        self.assertEqual(current[:len(self.original)], self.original)
        self.assertEqual(current.count(install.BEGIN), 1)
        self.assertEqual((self.target / "AGENTS.md").stat().st_mode & 0o777, 0o640)
        backup = Path(result["receipt"]).parent / "AGENTS.before.md"
        self.assertEqual(backup.read_bytes(), self.original)
        self.assertEqual((self.target / "app.txt").read_bytes(), b"application sentinel\x00unchanged")
        for name in validate_package.SKILLS:
            self.assertEqual(install.tree_fingerprint(ROOT / "skills" / name),
                             install.tree_fingerprint(self.target / ".agents/skills" / name))

    def test_identical_rerun_is_noop(self):
        install.apply_plan(install.make_plan(ROOT, self.target))
        before = snapshot(self.target)
        self.assertEqual(install.apply_plan(install.make_plan(ROOT, self.target))["status"], "NOOP")
        self.assertEqual(snapshot(self.target), before)

    def test_missing_agents_is_created(self):
        (self.target / "AGENTS.md").unlink()
        result = install.apply_plan(install.make_plan(ROOT, self.target))
        self.assertEqual((self.target / "AGENTS.md").read_bytes().count(install.BEGIN), 1)
        self.assertFalse((Path(result["receipt"]).parent / "AGENTS.before.md").exists())

    def test_empty_agents_is_backed_up(self):
        (self.target / "AGENTS.md").write_bytes(b"")
        result = install.apply_plan(install.make_plan(ROOT, self.target))
        self.assertEqual((Path(result["receipt"]).parent / "AGENTS.before.md").read_bytes(), b"")

    def test_differing_skill_refused_before_mutation(self):
        conflict = self.target / ".agents/skills/courtside-product-design"
        conflict.mkdir(parents=True)
        (conflict / "SKILL.md").write_text("custom skill", encoding="utf-8")
        before = snapshot(self.target)
        with self.assertRaisesRegex(ValueError, "differs"):
            install.make_plan(ROOT, self.target)
        self.assertEqual(snapshot(self.target), before)

    def test_modified_installed_document_refused(self):
        install.apply_plan(install.make_plan(ROOT, self.target))
        (self.target / ".courtside/intelligence-v2/SOUL.md").write_text("later user edit", encoding="utf-8")
        before = snapshot(self.target)
        with self.assertRaisesRegex(ValueError, "differs"):
            install.make_plan(ROOT, self.target)
        self.assertEqual(snapshot(self.target), before)

    def test_partial_or_differing_integration_refused(self):
        for content in (install.BEGIN, install.BEGIN + b"\ncustom\n" + install.END):
            with self.subTest(content=content):
                (self.target / "AGENTS.md").write_bytes(self.original + content)
                before = snapshot(self.target)
                with self.assertRaisesRegex(ValueError, "merge manually"):
                    install.make_plan(ROOT, self.target)
                self.assertEqual(snapshot(self.target), before)

    def test_root_override_refused(self):
        (self.target / "AGENTS.override.md").write_text("effective custom policy", encoding="utf-8")
        before = snapshot(self.target)
        with self.assertRaisesRegex(ValueError, "shadow"):
            install.make_plan(ROOT, self.target)
        self.assertEqual(snapshot(self.target), before)

    def test_symlink_instruction_refused(self):
        original_file = self.target / "original.md"
        (self.target / "AGENTS.md").rename(original_file)
        (self.target / "AGENTS.md").symlink_to(original_file)
        with self.assertRaisesRegex(ValueError, "symbolic link"):
            install.make_plan(ROOT, self.target)
        self.assertEqual(original_file.read_bytes(), self.original)

    def test_symlink_parent_refused(self):
        elsewhere = Path(self.temp.name) / "elsewhere"
        elsewhere.mkdir()
        (self.target / ".agents").symlink_to(elsewhere, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symbolic link"):
            install.make_plan(ROOT, self.target)
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_regular_file_parent_refused_before_mutation(self):
        (self.target / ".agents").write_text("existing unrelated file", encoding="utf-8")
        before = snapshot(self.target)
        with self.assertRaisesRegex(ValueError, "not a directory"):
            install.make_plan(ROOT, self.target)
        self.assertEqual(snapshot(self.target), before)

    def test_concurrent_instruction_edit_preserved(self):
        plan = install.make_plan(ROOT, self.target)
        later = self.original + b"\nLater user edit"
        (self.target / "AGENTS.md").write_bytes(later)
        with self.assertRaisesRegex(ValueError, "changed since preview"):
            install.apply_plan(plan)
        self.assertEqual((self.target / "AGENTS.md").read_bytes(), later)
        self.assertFalse((self.target / ".agents").exists())

    def test_destination_appearing_during_staging_is_preserved(self):
        plan = install.make_plan(ROOT, self.target)
        conflict = self.target / ".agents/skills/courtside-product-design"
        conflict.mkdir(parents=True)
        (conflict / "user.txt").write_text("keep", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "appeared during staging"):
            install.apply_plan(plan)
        self.assertEqual((conflict / "user.txt").read_text(), "keep")
        self.assertEqual((self.target / "AGENTS.md").read_bytes(), self.original)

    def test_handled_failure_rolls_back_published_directories(self):
        plan = install.make_plan(ROOT, self.target)
        real_replace = os.replace
        def fail_agents(source, destination):
            if Path(destination) == self.target / "AGENTS.md":
                raise OSError("injected write failure")
            return real_replace(source, destination)
        with mock.patch.object(install.os, "replace", side_effect=fail_agents):
            with self.assertRaisesRegex(ValueError, "rolled back"):
                install.apply_plan(plan)
        self.assertEqual((self.target / "AGENTS.md").read_bytes(), self.original)
        self.assertFalse((self.target / ".courtside/intelligence-v2").exists())
        self.assertFalse((self.target / ".agents/skills").exists())
        self.assertFalse(list(self.target.glob(".courtside-stage-*")))
        self.assertTrue(list(self.target.glob(".courtside/backups/*/receipt.json")))

    def test_receipt_failure_after_append_restores_original(self):
        plan = install.make_plan(ROOT, self.target)
        real_write = install.atomic_write
        def fail_completed_receipt(path, content, mode=0o644):
            if path.name == "receipt.json" and b'"COMPLETED"' in content:
                raise OSError("injected final receipt failure")
            return real_write(path, content, mode)
        with mock.patch.object(install, "atomic_write", side_effect=fail_completed_receipt):
            with self.assertRaisesRegex(ValueError, "rolled back"):
                install.apply_plan(plan)
        self.assertEqual((self.target / "AGENTS.md").read_bytes(), self.original)
        self.assertFalse((self.target / ".courtside/intelligence-v2").exists())
        self.assertFalse((self.target / ".agents/skills").exists())

    def test_source_target_overlap_refused(self):
        with self.assertRaisesRegex(ValueError, "overlap"):
            install.make_plan(ROOT, ROOT)


class PackageTests(unittest.TestCase):
    def test_distribution_validates(self):
        result = validate_package.validate(ROOT, require_manifest=True)
        self.assertEqual(result["skills"], 8)
        self.assertTrue(result["manifest_verified"])

    def test_tampering_detected(self):
        with tempfile.TemporaryDirectory(prefix="courtside-tamper-") as temp:
            copy = Path(temp) / "package"
            shutil.copytree(ROOT, copy)
            with (copy / "SOUL.md").open("a", encoding="utf-8") as stream:
                stream.write("\nChanged after manifest.\n")
            with self.assertRaisesRegex(ValueError, "Manifest"):
                validate_package.validate(copy, require_manifest=True)

    def test_standalone_skills_have_local_required_links(self):
        for name in validate_package.SKILLS:
            folder = ROOT / "skills" / name
            with tempfile.TemporaryDirectory(prefix="courtside-standalone-") as temp:
                copied = Path(temp) / name
                shutil.copytree(folder, copied)
                validate_package.metadata(copied / "SKILL.md")
                self.assertTrue((copied / "references/standards.md").is_file())
                self.assertTrue((copied / "references/worked-example.md").is_file())


class SyntheticTests(unittest.TestCase):
    def test_all_teaching_invariants(self):
        self.assertEqual(synthetic.run_checks()["status"], "PASS")

    def test_duplicate_conflict_is_not_silently_replaced(self):
        store = {}
        first = synthetic.Event("p", "e", "a", "s", 1, 10, 11, "OUT")
        conflict = synthetic.Event("p", "e", "a", "s", 1, 10, 11, "AVAILABLE")
        synthetic.ingest(store, first)
        with self.assertRaises(ValueError):
            synthetic.ingest(store, conflict)
        self.assertEqual(store[("p", "e")], first)

    def test_infeasible_duplicate_and_excluded_rosters_rejected(self):
        a, b, c, d, e = synthetic.ROSTER
        self.assertFalse(synthetic.feasible((a, a, d), 18))
        self.assertFalse(synthetic.feasible((a, b, e), 18))
        self.assertFalse(synthetic.feasible((b, c, d), 18, frozenset({"B"})))
        self.assertTrue(synthetic.feasible((b, c, d), 18))

    def test_no_future_or_wrong_identity_history(self):
        store = {}
        event = synthetic.Event("p", "e", "a", "s", 1, 10, 12, "OUT")
        synthetic.ingest(store, event)
        self.assertIsNone(synthetic.as_of(store, "p", "a", "s", 11))
        self.assertEqual(synthetic.as_of(store, "p", "a", "s", 12), event)
        self.assertIsNone(synthetic.as_of(store, "p", "other", "s", 20))


if __name__ == "__main__":
    unittest.main()
