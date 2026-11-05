"""Serialize native production backups; verify completion before retaining two."""
from pathlib import Path
import argparse
import fcntl
import json
import os
import shutil
import subprocess
import sys
from backup_retention import GENERATION, clean_incomplete, rotate, verified


def run_backup(database_dir, destination, native_script, runner=subprocess.run):
    destination = Path(destination)
    database_dir = Path(database_dir)
    destination.mkdir(parents=True, exist_ok=True, mode=0o700)
    if destination.is_symlink():
        raise ValueError('Linked backup root refused')
    with (destination / '.backup.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        clean_incomplete(destination)
        required = sum(p.stat().st_size for p in database_dir.glob('*.sqlite3'))
        if required == 0 or shutil.disk_usage(destination).free < required * 1.15 + 512 * 1024**2:
            raise RuntimeError('Insufficient free space for a verified replacement; existing backups retained')
        before = {p.name for p in destination.iterdir()}
        try:
            result = runner([sys.executable, str(native_script), '--database-dir', str(database_dir), '--destination', str(destination)], check=True, capture_output=True, text=True)
            receipt = json.loads(result.stdout)
            created = Path(receipt['path'])
            if receipt.get('status') != 'VERIFIED' or created.parent != destination or not GENERATION.fullmatch(created.name) or created.name in before or not verified(created):
                raise RuntimeError('Native backup did not produce a new verified generation')
        except BaseException:
            # These are this attempt's unverified outputs, never prior backups.
            for path in destination.iterdir():
                if path.name not in before and GENERATION.fullmatch(path.name) and not path.is_symlink() and path.is_dir() and not verified(path):
                    shutil.rmtree(path)
            raise
        return {'status': 'VERIFIED', 'path': str(created), **rotate(destination)}


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database-dir', default='/home/lyonsjx/apps/courtside/data')
    parser.add_argument('--destination', default='/home/lyonsjx/backups/courtside')
    parser.add_argument('--native-script', default='/home/lyonsjx/apps/courtside/reports/hoxbox-migration/backup.py')
    args = parser.parse_args()
    print(json.dumps(run_backup(args.database_dir, args.destination, args.native_script)))
