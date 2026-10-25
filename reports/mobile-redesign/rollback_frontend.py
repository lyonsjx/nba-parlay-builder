"""Run on hoxbox only if a rollback is requested. Does not touch backend/data."""
from pathlib import Path
import ctypes,hashlib,os,subprocess
root=Path('/home/lyonsjx/apps/courtside'); active=root/'web'; previous=root/'.web-rollback-mobile-20261023'
assert root.exists() and previous.is_dir(),'Run on hoxbox with the saved rollback present'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
if sha(active/'index.html')=='733aaeee30130193a27823074e422ff8bd8fb846b4484ecd218c7475190c0995':
 print('Original frontend already active; no change.')
else:
 assert sha(active/'index.html')=='94366e4c64e8432ac695a9a52421324375cdb5bc4ca4a3e786496e9cbdce81a8','Unexpected active release; inspect before rollback'
 assert sha(previous/'index.html')=='733aaeee30130193a27823074e422ff8bd8fb846b4484ecd218c7475190c0995','Unexpected rollback contents'
 state=lambda:subprocess.check_output(['systemctl','--user','show','courtside.service','-p','MainPID','-p','NRestarts'],text=True)
 before=state();lib=ctypes.CDLL(None,use_errno=True)
 if lib.renameat2(-100,os.fsencode(active),-100,os.fsencode(previous),2):raise OSError(ctypes.get_errno(),'Atomic rollback failed')
 assert state()==before
 print('Original frontend restored; backend unchanged. Refresh the browser.')
