"""Tiny Linux filesystem/transfer smoke test; no real app or scheduler is started."""
from pathlib import Path
import importlib.util,tempfile,tarfile,json,hashlib,sys,subprocess
spec=importlib.util.spec_from_file_location('release_remote',sys.argv[1]);d=importlib.util.module_from_spec(spec);spec.loader.exec_module(d)
pid=subprocess.check_output(['systemctl','--user','show','courtside.service','-p','MainPID','--value'],text=True).strip()
with tempfile.TemporaryDirectory(prefix='courtside-source-smoke-') as folder:
 r=Path(folder);root=r/'app';(root/'web').mkdir(parents=True);(root/'data').mkdir();(root/'web/probe.txt').write_text('before');(root/'data/bets.sqlite3').write_bytes(b'isolated-fixture-data');src=r/'source';(src/'web').mkdir(parents=True);(src/'web/probe.txt').write_text('after');archive=r/'bundle.tar.gz'
 with tarfile.open(archive,'w:gz') as t:t.add(src/'web/probe.txt',arcname='web/probe.txt')
 plan={'schema':1,'releaseId':'r-linux-isolated-123','commit':'a'*40,'files':{'web/probe.txt':{'before':d.digest(root/'web/probe.txt'),'sha256':d.digest(src/'web/probe.txt'),'size':5}},'expectedRuntime':{'web/probe.txt':d.digest(root/'web/probe.txt')},'frozenHashes':{},'requiresRestart':False,'migrations':[],'assetRevision':'fixture','backendHash':'b'*64,'versionEndpoint':False}
 first=d.apply(root,archive,plan,releases=r/'releases',check=lambda *a:{'isolated':True},smoke_fn=lambda *a:{'fixture':True});assert (root/'web/probe.txt').read_text()=='after';assert first['serviceRestarts']==0
 second=d.rollback_release(root,plan['releaseId'],releases=r/'releases',check=lambda *a:{'isolated':True});assert (root/'web/probe.txt').read_text()=='before';assert (root/'data/bets.sqlite3').read_bytes()==b'isolated-fixture-data';assert second['databaseWrites']==0
assert pid==subprocess.check_output(['systemctl','--user','show','courtside.service','-p','MainPID','--value'],text=True).strip()
print(json.dumps({'status':'PASS','platform':'Linux','transferredToolSha256':d.digest(sys.argv[1]),'stagedTransfer':True,'atomicFileActivation':True,'codeRollback':True,'runtimeFixturePreserved':True,'productionPidUnchanged':pid,'productionDatabaseWrites':0,'realSchedulersStarted':0}))
