from pathlib import Path
import shutil
root=Path('/home/lyonsjx/apps/courtside');source=root/'reports/hoxbox-migration/backup.py';backup=Path.home()/'.local/state/courtside-ops/backup.py-before-operations'
assert not backup.exists();shutil.copy2(source,backup)
s=source.read_text();needle="(dest/'manifest.json').write_text"
block="""ops=Path('/home/lyonsjx/.local/lib/courtside-ops')
shutil.copytree(ops,dest/'operations',ignore=shutil.ignore_patterns('__pycache__','*.pyc','update_backup.py'))
manifest['operationalFiles']={str(p.relative_to(dest)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (dest/'operations').rglob('*') if p.is_file()}
"""
assert needle in s;s=s.replace(needle,block+needle);source.write_text(s)
print('Backup includes operational helpers before writing its COMPLETE marker')
