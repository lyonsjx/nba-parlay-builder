import copy,hashlib,json,tarfile,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from datetime import datetime,timezone,timedelta
from tools import deployment_remote as d
from release_state import RuntimeVersion

class DeploymentTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.base=Path(self.tmp.name);self.root=self.base/'app';self.root.mkdir();(self.root/'web').mkdir();(self.root/'web/app.js').write_text('original');(self.root/'data').mkdir();self.db=self.root/'data/bets.sqlite3';self.db.write_bytes(b'never replace');self.calls=[]
  self.plan={'schema':1,'releaseId':'r-fixture-123','commit':'a'*40,'files':{'web/app.js':{'sha256':hashlib.sha256(b'new').hexdigest(),'size':3,'before':d.digest(self.root/'web/app.js')}},'expectedRuntime':{'web/app.js':d.digest(self.root/'web/app.js')},'frozenHashes':{},'requiresRestart':False,'migrations':[],'assetRevision':'fixture','backendHash':'b'*64,'versionEndpoint':False}
  src=self.base/'src';src.mkdir();(src/'web').mkdir();(src/'web/app.js').write_text('new');self.archive=self.base/'source.tar.gz'
  with tarfile.open(self.archive,'w:gz') as t:t.add(src/'web/app.js',arcname='web/app.js')
 def apply(self,**kw):return d.apply(self.root,self.archive,self.plan,releases=self.base/'releases',check=lambda *a:{'healthy':True},restart_fn=lambda:self.calls.append('restart'),ready=lambda *a:None,smoke_fn=lambda *a:{'healthy':True},**kw)
 def test_source_only_transfer_receipt_and_no_restart_or_data_write(self):
  result=self.apply();self.assertEqual((self.root/'web/app.js').read_text(),'new');self.assertEqual(self.db.read_bytes(),b'never replace');self.assertEqual(result['serviceRestarts'],0);self.assertTrue(Path(result['rollbackDirectory']).is_dir());self.assertEqual(result['databaseWrites'],0)
 def test_exclusion_rules_cover_data_secrets_state_archives_and_traversal(self):
  for f in ['data/bets.sqlite3','data/shadow_forecasts.sqlite3-wal','web/postgame-data/index.json','.env','ops/runtime.env','private/key.json','logs/runtime.log','backups/source.py','../server.py','/server.py','web/../server.py','reports/audit/predictions.json','models/minutes-role-v1.json','deploy/release.json','ops/courtside.service','requirements.txt']:
   with self.subTest(f=f),self.assertRaises(ValueError):d.safe_path(self.root,f,True,{})
 def test_frozen_paths_cannot_be_changed_even_when_called_source(self):
  with self.assertRaises(ValueError):d.safe_path(self.root,'recommendations.py',True,{'recommendations.py':'hash'})
 def test_symlink_cannot_escape_root(self):
  (self.root/'web/external').symlink_to(self.base,target_is_directory=True)
  with self.assertRaises(ValueError):d.safe_path(self.root,'web/external/secret.json',True,{})
 def test_archive_links_extra_files_and_duplicate_names_rejected(self):
  import io
  for mode in ('link','extra','duplicate'):
   self.plan['releaseId']='r-fixture-'+mode
   with tarfile.open(self.archive,'w:gz') as t:
    info=tarfile.TarInfo('web/app.js');info.size=3
    if mode=='link':info.type=tarfile.SYMTYPE;info.linkname='/tmp/secret';info.size=0;t.addfile(info)
    else:
     t.addfile(info,io.BytesIO(b'new'));other=tarfile.TarInfo('web/app.js' if mode=='duplicate' else 'web/x.js');other.size=3;t.addfile(other,io.BytesIO(b'new'))
   with self.assertRaises(ValueError):self.apply()
   self.assertEqual((self.root/'web/app.js').read_text(),'original')
 def test_changed_production_source_refuses_before_install(self):
  (self.root/'web/app.js').write_text('independent change')
  with self.assertRaisesRegex(RuntimeError,'drift'):self.apply()
  self.assertEqual((self.root/'web/app.js').read_text(),'independent change')
 def test_checksum_corruption_refuses_transfer(self):
  self.plan['files']['web/app.js']['sha256']='c'*64
  with self.assertRaisesRegex(ValueError,'checksum'):self.apply()
 def test_failure_restores_only_source_and_retains_database(self):
  with patch.object(d,'smoke',side_effect=RuntimeError('fail')):
   with self.assertRaises(RuntimeError):d.apply(self.root,self.archive,self.plan,releases=self.base/'releases',check=lambda *a:{},smoke_fn=lambda *a:(_ for _ in ()).throw(RuntimeError('fail')))
  self.assertEqual((self.root/'web/app.js').read_text(),'original');self.assertEqual(self.db.read_bytes(),b'never replace');self.assertFalse((self.root/'deploy/release.json').exists())
 def test_manual_rollback_does_not_restore_data(self):
  self.apply();self.db.write_bytes(b'new normal settlement')
  r=d.rollback_release(self.root,self.plan['releaseId'],self.base/'releases',check=lambda *a:{})
  self.assertEqual((self.root/'web/app.js').read_text(),'original');self.assertEqual(self.db.read_bytes(),b'new normal settlement');self.assertEqual(r['status'],'manually-rolled-back')
 def test_migrations_cannot_be_smuggled_into_source_release(self):
  self.plan['migrations']=['ALTER TABLE bets']
  with self.assertRaisesRegex(ValueError,'separate'):self.apply()
 def test_python_cannot_be_deployed_without_restart(self):
  self.plan['files']={'server.py':{'sha256':'a'*64,'size':1,'before':None}}
  with self.assertRaisesRegex(ValueError,'restart'):self.apply()
 def test_healthy_guard_does_not_restart_and_checks_pending_queue(self):
  with patch.object(d,'service',return_value={'ActiveState':'active'}),patch.object(d,'get',return_value={'operations':{'leaseOwned':True,'error':None,'activeJob':'running'}}),patch.object(d,'pending',return_value=1):
   with self.assertRaisesRegex(RuntimeError,'collection'):d.guard(d.PRODUCTION,True)
 def test_completed_slate_is_idle_only_with_fresh_schedule_success(self):
  ops={'leaseOwned':True,'error':None,'activeJob':None,'nextWindow':None,'lastScheduleSuccess':datetime.now(timezone.utc).isoformat()}
  def cached(path,*args):return {'operations':ops} if path=='/api/insights' else {'settlementService':{'running':False,'error':None},'exactOptimizer':{'settlement':{'running':False,'error':None}}} if path=='/api/shadow/report' else {}
  with patch.object(d,'service',return_value={'ActiveState':'active'}),patch.object(d,'get',side_effect=cached),patch.object(d,'pending',return_value=0),patch.object(d.subprocess,'run',return_value=type('Result',(),{'stdout':'inactive\ninactive\n'})()):
   self.assertTrue(d.guard(d.PRODUCTION,True))
   ops['lastScheduleSuccess']=(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat()
   with self.assertRaisesRegex(RuntimeError,'schedule success'):d.guard(d.PRODUCTION,True)
 def test_restart_guard_blocks_both_research_settlers_and_unknown_or_error_status(self):
  ops={'leaseOwned':True,'error':None,'activeJob':None,'nextWindow':None,'lastScheduleSuccess':datetime.now(timezone.utc).isoformat()}
  valid={'settlementService':{'running':False,'error':None},'exactOptimizer':{'settlement':{'running':False,'error':None}}}
  cases=[]
  for worker in ('pilot','exact'):
   for state in ({'running':True,'error':None},{'running':False,'error':'read failure'},{},None):
    report=copy.deepcopy(valid)
    if worker=='pilot':report['settlementService']=state
    else:report['exactOptimizer']['settlement']=state
    cases.append(report)
  for report in cases:
   def cached(path,*args):return {'operations':ops} if path=='/api/insights' else report if path=='/api/shadow/report' else {}
   with self.subTest(report=report),patch.object(d,'service',return_value={'ActiveState':'active'}),patch.object(d,'get',side_effect=cached),patch.object(d,'pending',return_value=0):
    with self.assertRaisesRegex(RuntimeError,'Research settlement'):d.guard(d.PRODUCTION,True)

 def test_backend_requires_backup_before_any_write(self):
  self.plan['requiresRestart']=True
  with self.assertRaisesRegex(RuntimeError,'backup'):self.apply(backup_fn=lambda *a:(_ for _ in ()).throw(RuntimeError('backup unavailable')))
  self.assertEqual((self.root/'web/app.js').read_text(),'original')
 def test_independent_health_probes_overlap_without_skipping_a_worker(self):
  import threading
  from types import SimpleNamespace
  barrier=threading.Barrier(4,timeout=3);seen=[];lock=threading.Lock()
  ops={'leaseOwned':True,'error':None,'activeJob':None,'nextWindow':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()}
  def read(path,*args):
   if path=='/api/insights':return {'operations':ops}
   with lock:seen.append(path)
   barrier.wait()
   return {'settlementService':{'running':False,'error':None},'exactOptimizer':{'settlement':{'running':False,'error':None}}} if path=='/api/shadow/report' else {}
  with patch.object(d,'service',return_value={'ActiveState':'active'}),patch.object(d,'get',side_effect=read),patch.object(d,'pending',return_value=0),patch.object(d.subprocess,'run',return_value=SimpleNamespace(stdout='inactive\ninactive\n')):
   self.assertTrue(d.guard(d.PRODUCTION,True))
  self.assertEqual(set(seen),{'/api/bets','/api/model-health','/api/slate-boost','/api/shadow/report'})
 def test_any_parallel_health_read_failure_still_blocks_restart(self):
  ops={'leaseOwned':True,'error':None,'activeJob':None,'nextWindow':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()}
  for failed in ('/api/bets','/api/model-health','/api/slate-boost','/api/shadow/report'):
   def read(path,*args):
    if path=='/api/insights':return {'operations':ops}
    if path==failed:raise TimeoutError('fixture report unavailable')
    return {}
   with self.subTest(failed=failed),patch.object(d,'service',return_value={'ActiveState':'active'}),patch.object(d,'get',side_effect=read),patch.object(d,'pending',return_value=0):
    with self.assertRaises(TimeoutError):d.guard(d.PRODUCTION,True)
 def test_registry_pins_cannot_be_omitted_from_manifest(self):
  (self.root/'docs').mkdir();(self.root/'docs/model-health-models.json').write_text(json.dumps({'models':[{'integrityFiles':{'recommendations.py':'x'}}]}))
  with self.assertRaisesRegex(ValueError,'frozen identity'):self.apply()

class VersionTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);(self.root/'deploy').mkdir();(self.root/'server.py').write_text('stable');self.m={'releaseId':'r-version-1','commit':'a'*40,'backendHash':'b'*64,'runtimeHashes':{'server.py':d.digest(self.root/'server.py')},'status':'complete'};self.save();self.runtime=RuntimeVersion(self.root)
 def save(self):d.write_json(self.root/'deploy/release.json',self.m)
 def test_loaded_backend_assets_and_completion_agree(self):
  v=self.runtime.report('assets','assets','r-version-1','b'*64);self.assertTrue(v['complete']);self.assertTrue(v['frontend']['browserMatches']);self.assertTrue(v['readOnly'])
 def test_new_python_not_loaded_is_incomplete(self):
  self.m.update(releaseId='r-version-2',backendHash='c'*64);self.save();self.assertFalse(self.runtime.report('assets')['complete'])
 def test_static_release_does_not_require_unnecessary_backend_restart(self):
  self.m.update(releaseId='r-version-2');self.save();v=self.runtime.report('same-assets','same-assets','r-version-1','b'*64);self.assertTrue(v['complete']);self.assertTrue(v['frontend']['browserMatches']);self.assertFalse(v['frontend']['releaseMatches'])
 def test_stale_browser_and_partial_release_are_explicit(self):
  self.assertFalse(self.runtime.report('new-assets','old-assets')['frontend']['browserMatches']);self.m['status']='activating';self.save();self.assertFalse(self.runtime.report('assets')['complete'])
 def test_source_drift_is_not_complete(self):
  (self.root/'server.py').write_text('independent');self.assertFalse(self.runtime.report('assets')['complete'])
if __name__=='__main__':unittest.main()
