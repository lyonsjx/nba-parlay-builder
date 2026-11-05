"""Two verified generations, with deletion confined to the backup directory.

Call under the producer/transfer lock, after the new generation is verified.
Production verification is the native SQLite backup's COMPLETE + integrity
manifest; off-host verification additionally requires its verifier receipt.
"""
from datetime import datetime, timezone
from pathlib import Path
import json
import re
import shutil

GENERATION = re.compile(r'daily-\d{8}T\d{6}\.\d{6}Z')
PARTIAL = re.compile(r'\.(?:incoming|interrupted-transfer|partial-full-transfer)-daily-\d{8}T\d{6}\.\d{6}Z')
TRANSFER_FILE = re.compile(r'\.[A-Za-z0-9_-]+\.sqlite3\.[A-Za-z0-9]{6,}')
CORE = {'bets.sqlite3', 'forecasts.sqlite3', 'shadow_forecasts.sqlite3'}


def metadata(path):
    if path.is_symlink() or path.stat().st_size > 2_000_000:
        raise ValueError('Invalid backup metadata')
    return json.loads(path.read_text())


def verified(folder, offhost=False):
    folder = Path(folder)
    if folder.is_symlink():
        raise ValueError('Linked backup generation refused')
    if not folder.is_dir() or not (folder / 'COMPLETE').is_file() or (folder / 'COMPLETE').is_symlink():
        return False
    try:
        manifest = metadata(folder / 'manifest.json')
        created = datetime.fromisoformat(manifest['createdAt'])
        named = datetime.strptime(folder.name, 'daily-%Y%m%dT%H%M%S.%fZ').replace(tzinfo=timezone.utc)
        if not 0 <= (created - named).total_seconds() <= 60:
            return False
        dbs = manifest['databases']
        if not CORE <= set(dbs):
            return False
        for name, record in dbs.items():
            if not re.fullmatch(r'[A-Za-z0-9_-]+\.sqlite3', name):
                return False
            path = folder / name
            if record.get('integrity') != 'ok' or not isinstance(record.get('tables'), dict) or path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
                return False
        if offhost:
            receipt = metadata(folder / 'OFFHOST-VERIFIED.json')
            if receipt.get('status') != 'VERIFIED' or receipt.get('generation') != folder.name or receipt.get('createdAt') != manifest['createdAt'] or not receipt.get('verifiedAt'):
                return False
            if set(receipt['databases']) != set(dbs):
                return False
            for name, record in receipt['databases'].items():
                if record.get('integrity') != 'ok' or record.get('tables') != dbs[name]['tables'] or not re.fullmatch('[a-f0-9]{64}', record.get('sha256', '')):
                    return False
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def rotate(root, offhost=False):
    root = Path(root)
    if root.is_symlink():
        raise ValueError('Linked backup root refused')
    candidates = sorted(p for p in root.iterdir() if GENERATION.fullmatch(p.name))
    good = [p for p in candidates if verified(p, offhost)]
    # An incomplete/failed new backup never displaces a verified recovery point.
    kept = good[-2:]
    removed = []
    if len(kept) == 2:
        for folder in good[:-2]:
            shutil.rmtree(folder)
            removed.append(folder.name)
    return {'kept': [p.name for p in kept], 'removed': removed, 'retention': 'Two newest verified generations'}


def clean_transfers(root, preserve=()):
    """Only recognized abandoned transfer paths; caller holds the transfer lock."""
    root = Path(root)
    if root.is_symlink():
        raise ValueError('Linked backup root refused')
    removed = []
    for path in root.iterdir():
        if path.name in preserve or not PARTIAL.fullmatch(path.name):
            continue
        if path.is_symlink():
            raise ValueError('Linked transfer directory refused')
        if path.is_dir():
            shutil.rmtree(path)
            removed.append(path.name)
    return removed


def clean_incomplete(root):
    """A crashed producer's partials can be removed once two good copies exist."""
    root = Path(root)
    if root.is_symlink():
        raise ValueError('Linked backup root refused')
    candidates = [p for p in root.iterdir() if GENERATION.fullmatch(p.name)]
    good = [p for p in candidates if verified(p)]
    removed = []
    if len(good) >= 2:
        for path in candidates:
            if path not in good and not (path / 'COMPLETE').exists() and path.is_dir():
                shutil.rmtree(path)
                removed.append(path.name)
    return removed


def clean_transfer_files(folder):
    """Remove rsync scratch files after transfer success, before verification."""
    folder = Path(folder)
    if folder.is_symlink():
        raise ValueError('Linked transfer directory refused')
    for path in folder.iterdir():
        if path.name == '.rsync-partial' or TRANSFER_FILE.fullmatch(path.name):
            if path.is_symlink():
                raise ValueError('Linked transfer scratch path refused')
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
