#!/usr/bin/env python3
"""Preview-first repository install, preserving existing AGENTS.md bytes."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
from validate_package import SKILLS, digest, files_at, validate

BEGIN = b"<!-- COURTSIDE-INTELLIGENCE-V2:BEGIN -->"
END = b"<!-- COURTSIDE-INTELLIGENCE-V2:END -->"


class InstallError(ValueError):
    pass


def no_links(path: Path) -> None:
    for candidate in (path, *path.parents):
        if candidate.is_symlink():
            raise InstallError(f"Refusing symbolic link in installation path: {candidate}")
    for parent in path.parents:
        if parent.exists() and not parent.is_dir():
            raise InstallError(f"Installation parent is not a directory: {parent}")


def tree_fingerprint(path: Path) -> dict[str, str]:
    if not path.is_dir():
        raise InstallError(f"Expected directory: {path}")
    return {p.relative_to(path).as_posix(): digest(p) for p in files_at(path)}


def present(path: Path) -> bool:
    return path.exists() or path.is_symlink()


def instruction_bytes(path: Path) -> bytes | None:
    if not present(path):
        return None
    no_links(path)
    if not path.is_file():
        raise InstallError(f"Expected regular instruction file: {path}")
    value = path.read_bytes()
    value.decode("utf-8")
    return value


def append_block(old: bytes | None, block: bytes) -> bytes:
    original = old or b""
    if BEGIN in original or END in original:
        if original.count(BEGIN) == original.count(END) == 1 and block in original:
            return original
        raise InstallError("Existing Courtside block is different or incomplete; merge manually.")
    separator = b"" if not original else (b"\n" if original.endswith(b"\n") else b"\n\n")
    return original + separator + block


def make_plan(source: Path, target: Path) -> dict:
    source = source.resolve(strict=True)
    target = Path(os.path.abspath(target.expanduser()))
    no_links(target)
    if not target.is_dir():
        raise InstallError("Target must be an existing repository directory.")
    if source.is_relative_to(target) or target.is_relative_to(source):
        raise InstallError("Source and target overlap; use a separate repository.")
    validate(source, require_manifest=True)
    if present(target / "AGENTS.override.md"):
        raise InstallError("Root AGENTS.override.md would shadow AGENTS.md; integrate manually.")
    destinations = [(source, target / ".courtside/intelligence-v2")]
    destinations += [(source / "skills" / name, target / ".agents/skills" / name)
                     for name in sorted(SKILLS)]
    create = []
    unchanged = []
    for src, dst in destinations:
        no_links(dst)
        if present(dst):
            if tree_fingerprint(src) != tree_fingerprint(dst):
                raise InstallError(f"Existing destination differs; refusing overwrite: {dst}")
            unchanged.append((src, dst))
        else:
            create.append((src, dst))
    no_links(target / ".courtside/backups")
    agents = target / "AGENTS.md"
    old = instruction_bytes(agents)
    block = (source / "integration/AGENTS.append.md").read_bytes().strip() + b"\n"
    new = append_block(old, block)
    return {"source": source, "target": target, "create": create, "unchanged": unchanged,
            "agents": agents, "old": old, "new": new, "agents_changed": new != old,
            "agents_mode": (agents.stat().st_mode & 0o777) if old is not None else 0o644}


def public_plan(plan: dict) -> dict:
    return {"mode": "PREVIEW", "target": str(plan["target"]),
            "create_directories": [str(dst) for _, dst in plan["create"]],
            "identical_directories": [str(dst) for _, dst in plan["unchanged"]],
            "agents_action": ("append marked block" if plan["old"] is not None else "create with marked block")
                             if plan["agents_changed"] else "unchanged",
            "existing_agents_bytes_preserved": len(plan["old"] or b""),
            "resulting_agents_bytes": len(plan["new"]),
            "warning": "Review effective instruction size and nested overrides."
                       if len(plan["new"]) < 30000 else
                       "AGENTS.md approaches/exceeds the default combined instruction budget; review loading before applying.",
            "network_or_application_commands": "none"}


def atomic_write(path: Path, content: bytes, mode: int = 0o644) -> None:
    descriptor, tmp_name = tempfile.mkstemp(prefix=".courtside-write-", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def apply_plan(plan: dict) -> dict:
    if not plan["create"] and not plan["agents_changed"]:
        return {"status": "NOOP", "message": "All installed content is identical; no writes performed."}
    target = plan["target"]
    stage = Path(tempfile.mkdtemp(prefix=".courtside-stage-", dir=target))
    created_parents: list[Path] = []
    moved: list[tuple[Path, dict[str, str]]] = []
    changed_agents = False
    receipt_path = None

    def ensure_parent(path: Path) -> None:
        missing = []
        cursor = path
        while not cursor.exists():
            missing.append(cursor)
            cursor = cursor.parent
        for item in reversed(missing):
            no_links(item)
            item.mkdir()
            created_parents.append(item)

    try:
        staged = []
        for index, (src, dst) in enumerate(plan["create"]):
            copy = stage / str(index)
            shutil.copytree(src, copy)
            fingerprint = tree_fingerprint(src)
            if tree_fingerprint(copy) != fingerprint:
                raise InstallError(f"Staged copy differs: {src}")
            staged.append((copy, dst, fingerprint))
        # Recheck all relevant state before publishing staged directories.
        if instruction_bytes(plan["agents"]) != plan["old"]:
            raise InstallError("AGENTS.md changed since preview; no target content published.")
        if present(target / "AGENTS.override.md"):
            raise InstallError("AGENTS.override.md appeared during installation.")
        for _, dst, _ in staged:
            no_links(dst)
            if present(dst):
                raise InstallError(f"Destination appeared during staging: {dst}")
        for src, dst in plan["unchanged"]:
            no_links(dst)
            if tree_fingerprint(src) != tree_fingerprint(dst):
                raise InstallError(f"Destination changed during staging: {dst}")
        install_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:12]
        backup = target / ".courtside/backups" / install_id
        no_links(backup)
        ensure_parent(backup.parent)
        backup.mkdir()
        if plan["old"] is not None:
            before = backup / "AGENTS.before.md"
            before.write_bytes(plan["old"])
            os.chmod(before, 0o600)
        receipt_path = backup / "receipt.json"
        receipt = {"install_id": install_id, "status": "PREPARED", "target": str(target),
                   "agents_existed": plan["old"] is not None,
                   "agents_before_sha256": hashlib.sha256(plan["old"]).hexdigest() if plan["old"] is not None else None,
                   "agents_after_sha256": hashlib.sha256(plan["new"]).hexdigest(),
                   "created_directories": [str(dst) for _, dst in plan["create"]],
                   "backup": str(backup), "recovery": "Read INSTALL.md; preserve later user edits."}
        atomic_write(receipt_path, (json.dumps(receipt, indent=2) + "\n").encode(), 0o600)
        for copy, dst, fingerprint in staged:
            ensure_parent(dst.parent)
            no_links(dst)
            if present(dst):
                raise InstallError(f"Destination appeared before publication: {dst}")
            os.rename(copy, dst)
            moved.append((dst, fingerprint))
        if plan["agents_changed"]:
            if instruction_bytes(plan["agents"]) != plan["old"]:
                raise InstallError("AGENTS.md changed before append; refusing to overwrite.")
            atomic_write(plan["agents"], plan["new"], plan["agents_mode"])
            changed_agents = True
        receipt["status"] = "COMPLETED"
        atomic_write(receipt_path, (json.dumps(receipt, indent=2) + "\n").encode(), 0o600)
        return {"status": "INSTALLED", "receipt": str(receipt_path),
                "message": "Package and skills installed; existing AGENTS.md bytes preserved."}
    except Exception as exc:
        recovery = []
        if changed_agents:
            try:
                if instruction_bytes(plan["agents"]) != plan["new"]:
                    raise InstallError("AGENTS.md changed after install; retained for manual recovery")
                if plan["old"] is None:
                    plan["agents"].unlink()
                else:
                    atomic_write(plan["agents"], plan["old"], plan["agents_mode"])
            except Exception as rollback_error:
                recovery.append(str(rollback_error))
        for dst, fingerprint in reversed(moved):
            try:
                if tree_fingerprint(dst) != fingerprint:
                    raise InstallError(f"Installed destination changed; retained for recovery: {dst}")
                shutil.rmtree(dst)
            except Exception as rollback_error:
                recovery.append(str(rollback_error))
        for parent in reversed(created_parents):
            try:
                parent.rmdir()
            except OSError:
                pass  # Keep nonempty backup/receipt directories.
        detail = f"Install failed: {exc}. Own published changes rolled back where unchanged."
        if receipt_path:
            detail += f" Retained recovery receipt: {receipt_path}"
        if recovery:
            detail += " Manual recovery needed: " + "; ".join(recovery)
        raise InstallError(detail) from exc
    finally:
        shutil.rmtree(stage)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, type=Path)
    parser.add_argument("--apply", action="store_true", help="Write the inspected installation; default is preview")
    args = parser.parse_args()
    try:
        plan = make_plan(Path(__file__).resolve().parents[1], args.target)
        print(json.dumps(public_plan(plan), indent=2))
        if args.apply:
            print(json.dumps(apply_plan(plan), indent=2))
    except (ValueError, OSError, UnicodeError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
