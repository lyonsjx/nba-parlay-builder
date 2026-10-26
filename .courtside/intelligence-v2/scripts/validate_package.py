#!/usr/bin/env python3
"""Offline structural and integrity validation; Python 3.10+, standard library."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.dont_write_bytecode = True
VERSION = "2.0.0"
GENERATED = {"MANIFEST.json", "SHA256SUMS"}
SKILLS = {
    "courtside-task-routing", "courtside-product-design", "courtside-data-science",
    "courtside-software-engineering", "courtside-data-engineering",
    "courtside-optimization", "courtside-reliability-security", "courtside-quality-review",
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def files_at(root: Path) -> list[Path]:
    paths = sorted(root.rglob("*"))
    for path in paths:
        if path.is_symlink():
            raise ValueError(f"Symbolic link in package: {path.relative_to(root)}")
        if path.name in {".DS_Store", "__pycache__"} or path.suffix == ".pyc":
            raise ValueError(f"Unexpected runtime/OS artifact: {path.relative_to(root)}")
    return [p for p in paths if p.is_file()]


def inventory(root: Path) -> list[dict]:
    return [
        {"path": p.relative_to(root).as_posix(), "bytes": p.stat().st_size, "sha256": digest(p)}
        for p in files_at(root) if p.relative_to(root).as_posix() not in GENERATED
    ]


def metadata(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n") or "\n---\n" not in text[4:]:
        raise ValueError(f"Missing frontmatter: {path}")
    header = text[4:].split("\n---\n", 1)[0]
    result = {}
    for line in header.splitlines():
        key, sep, value = line.partition(":")
        if not sep or key not in {"name", "description"} or key in result:
            raise ValueError(f"Unexpected frontmatter field: {path}: {line}")
        result[key] = value.strip()
    if set(result) != {"name", "description"} or not all(result.values()):
        raise ValueError(f"Missing metadata fields: {path}")
    if result["name"] != path.parent.name or not re.fullmatch(r"[a-z0-9-]{1,63}", result["name"]):
        raise ValueError(f"Skill name mismatch: {path}")
    if len(result["description"]) > 1024:
        raise ValueError(f"Description too long: {path}")
    return result


def validate(root: Path, require_manifest: bool = False) -> dict:
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Package root is not a directory")
    required = {"README.md", "AGENTS.md", "SOUL.md", "TASK_ROUTING.md", "INSTALL.md",
                "QUALITY_GATES.md", "SOURCES.md", "integration/AGENTS.append.md",
                "standards/INDEX.md", "examples/synthetic_checks.py", "scripts/install.py"}
    files = files_at(root)
    names = {p.relative_to(root).as_posix() for p in files}
    if required - names:
        raise ValueError(f"Missing required files: {sorted(required - names)}")
    actual_skills = {p.parent.name for p in root.glob("skills/*/SKILL.md")}
    if actual_skills != SKILLS:
        raise ValueError(f"Skill inventory mismatch: {sorted(actual_skills)}")
    local_links = 0
    python_files = 0
    words = 0
    for path in files:
        text = path.read_text(encoding="utf-8")
        if not text.strip() or "\x00" in text:
            raise ValueError(f"Empty or invalid text file: {path}")
        if path.suffix == ".py":
            compile(text, str(path), "exec")
            python_files += 1
        if path.suffix != ".md":
            continue
        words += len(text.split())
        without_code = re.sub(r"```[^\n]*\n.*?```", "", text, flags=re.S)
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", without_code):
            target = target.strip().strip("<>")
            if target.startswith("#") or urlsplit(target).scheme:
                continue
            relative = unquote(target.split("#", 1)[0])
            destination = (path.parent / relative).resolve()
            if not destination.is_relative_to(root) or not destination.exists():
                raise ValueError(f"Broken/escaping local link: {path.relative_to(root)} -> {target}")
            if path.name == "SKILL.md" and not destination.is_relative_to(path.parent):
                raise ValueError(f"Skill entrypoint requires external reference: {path}")
            local_links += 1
    for name in sorted(SKILLS):
        folder = root / "skills" / name
        metadata(folder / "SKILL.md")
        for ref in ("standards.md", "worked-example.md"):
            if not (folder / "references" / ref).is_file():
                raise ValueError(f"Missing local skill reference: {name}/{ref}")
        ui_path = folder / "agents/openai.yaml"
        ui = ui_path.read_text(encoding="utf-8")
        for key in ("display_name", "short_description", "default_prompt"):
            match = re.search(rf"^  {key}: (.+)$", ui, re.M)
            if not match:
                raise ValueError(f"Missing UI field {key}: {name}")
            value = json.loads(match.group(1))
            if not isinstance(value, str):
                raise ValueError(f"Non-string UI value: {name}/{key}")
            if key == "short_description" and not 25 <= len(value) <= 64:
                raise ValueError(f"UI blurb length: {name}")
            if key == "default_prompt" and f"${name}" not in value:
                raise ValueError(f"UI prompt lacks invocation: {name}")
        if "allow_implicit_invocation: false" in ui:
            raise ValueError(f"Unexpected explicit-only policy: {name}")
    has_manifest = "MANIFEST.json" in names and "SHA256SUMS" in names
    if require_manifest and not has_manifest:
        raise ValueError("Distribution manifest and checksums are required")
    if has_manifest:
        manifest = json.loads((root / "MANIFEST.json").read_text(encoding="utf-8"))
        if manifest.get("version") != VERSION or manifest.get("files") != inventory(root):
            raise ValueError("Manifest does not match package contents")
        expected = {entry["path"]: entry["sha256"] for entry in manifest["files"]}
        expected["MANIFEST.json"] = digest(root / "MANIFEST.json")
        checksum_lines = (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
        parsed = {}
        for line in checksum_lines:
            sha, sep, name = line.partition("  ")
            if not sep or name in parsed or not re.fullmatch(r"[0-9a-f]{64}", sha):
                raise ValueError("Malformed or duplicate checksum entry")
            parsed[name] = sha
        if parsed != expected:
            raise ValueError("Checksum inventory mismatch")
    return {"status": "PASS", "files": len(files), "skills": len(SKILLS),
            "markdown_words": words, "local_links": local_links,
            "python_files_compiled": python_files, "manifest_verified": has_manifest}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--require-manifest", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(validate(args.root, args.require_manifest), indent=2))
    except (ValueError, OSError, UnicodeError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
