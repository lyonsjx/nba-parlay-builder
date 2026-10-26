#!/usr/bin/env python3
"""Rebuild package inventory after intentional edits; no network or target install."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
from validate_package import VERSION, digest, inventory


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, default=Path(__file__).resolve().parents[1])
    root = parser.parse_args().root.resolve(strict=True)
    entries = inventory(root)
    manifest = {"package": "courtside-engineering-intelligence", "version": VERSION,
                "prepared_date": "2026-10-26", "hash_algorithm": "sha256",
                "inventory_excludes": ["MANIFEST.json", "SHA256SUMS"], "files": entries}
    (root / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    checksums = [(entry["path"], entry["sha256"]) for entry in entries]
    checksums.append(("MANIFEST.json", digest(root / "MANIFEST.json")))
    (root / "SHA256SUMS").write_text(
        "".join(f"{sha}  {name}\n" for name, sha in sorted(checksums)), encoding="utf-8")
    print(f"Inventoried {len(entries)} payload files plus manifest and checksum file.")


if __name__ == "__main__":
    main()
