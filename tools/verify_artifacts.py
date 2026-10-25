"""Verify pinned research support; restore only named artifacts from a local store."""
from pathlib import Path
import argparse,hashlib,json,shutil
ROOT=Path(__file__).resolve().parents[1]
def sha(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as stream:
  for chunk in iter(lambda:stream.read(1024*1024),b''):h.update(chunk)
 return h.hexdigest()
def verify(restore=False,store=None):
 manifest=json.loads((ROOT/'deploy/artifacts.json').read_text());files={**manifest['frozenFiles'],**manifest.get('testSupport',{})};missing=[]
 for name,h in files.items():
  p=Path(name)
  if p.is_absolute() or '..' in p.parts or p.parts[0] not in ('reports','models','docs','web') and '/' in name:raise ValueError('Invalid artifact path')
  dest=ROOT/p
  if dest.is_file() and sha(dest)==h:continue
  if restore:
   source=Path(store or '/Users/jameslyons/courtside-artifacts/sha256')/h
   if not source.is_file() or sha(source)!=h:missing.append(name);continue
   if dest.exists():raise RuntimeError('Preserve conflicting artifact before restoration: '+name)
   dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,dest)
  else:missing.append(name)
 if missing:raise RuntimeError('Missing/changed artifacts: '+', '.join(missing))
 return {'verified':len(files),'productionDataTouched':False}
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--restore',action='store_true');p.add_argument('--store');a=p.parse_args();print(json.dumps(verify(a.restore,a.store)))
