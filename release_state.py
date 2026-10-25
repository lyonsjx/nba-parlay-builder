"""Read-only loaded-backend / installed-source release diagnostics."""
from pathlib import Path
import hashlib,json,re,threading,time
ROOT=Path(__file__).resolve().parent

def read_release(root):
 try:
  value=json.loads((Path(root)/'deploy/release.json').read_text())
  if not re.fullmatch(r'[a-z0-9.-]{3,100}',value['releaseId']):return {}
  return value
 except (OSError,ValueError,KeyError,TypeError):return {}

class RuntimeVersion:
 def __init__(self,root=ROOT):
  self.root=Path(root);self.loaded=read_release(root);self.lock=threading.Lock();self.cached=None;self.cache_key=None;self.until=0
 def report(self,assets,browser_assets=None,browser_release=None,browser_backend=None):
  installed=read_release(self.root);release=installed.get('releaseId');files=installed.get('runtimeHashes',{})
  with self.lock:
   key=(release,installed.get('status'))
   if self.cache_key!=key or time.monotonic()>=self.until:
    drift=[]
    for f,h in files.items():
     p=Path(f)
     if p.is_absolute() or '..' in p.parts or any(x in p.parts for x in ('data','.cache','.venv','private')):drift.append(f);continue
     try:got=hashlib.sha256((self.root/p).read_bytes()).hexdigest()
     except OSError:got=None
     if got!=h:drift.append(f)
    self.cached=drift;self.cache_key=key;self.until=time.monotonic()+15
   drift=list(self.cached or [])
  loaded=self.loaded.get('releaseId');backend=self.loaded.get('backendHash');compatible=bool(backend) and backend==installed.get('backendHash');complete=bool(files) and installed.get('status')=='complete' and compatible and not drift
  return {'schema':1,'backend':{'releaseId':loaded or 'unversioned','commit':self.loaded.get('commit'),'sourceHash':backend},'installed':{'releaseId':release or 'unversioned','commit':installed.get('commit'),'state':installed.get('status','unversioned'),'sourceMatches':bool(files) and not drift,'mismatchedFiles':drift},'frontend':{'assetRevision':assets,'browserReleaseId':browser_release,'releaseMatches':None if browser_release is None else browser_release==release,'browserMatches':None if browser_assets is None else browser_assets==assets and (browser_backend is None or browser_backend==backend)},'complete':complete,'readOnly':True}
RUNTIME=RuntimeVersion()
