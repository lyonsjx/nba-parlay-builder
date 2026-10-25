import unittest,json,io,tempfile
from pathlib import Path
from contextlib import redirect_stdout
from datetime import datetime,timezone,timedelta
from copy import deepcopy
from unittest.mock import patch
from tools import operations_health as h
NOW=datetime.now(timezone.utc)
def sample():
 stamp=NOW.isoformat()
 return {'collectedAt':stamp,'serviceActive':True,'research':{'status':'running','leaseOwned':True,'config':{'enabled':True},'lastScheduleSuccess':stamp,'lastCompletedRun':None,'startupChecks':{'modelErrors':{}},'recent':[]},'databases':{n:{'accessible':True} for n in h.CORE},'frozenArtifacts':{'B':True,'C':True,'H':True},'disk':{'free':50*1024**3,'fractionFree':.4},'backup':{'integrityVerified':True,'createdAt':stamp},'offhost':{'backupCreatedAt':stamp},'settlement':{'lastFinishedAt':stamp,'error':None},'journal':{'check':{'lastFinishedAt':stamp,'unavailableGames':0}},'recentApplicationErrors':[]}
class HealthTests(unittest.TestCase):
 def test_quiet_night_does_not_require_recent_collection(self):self.assertEqual(h.assess(sample(),NOW)['status'],'READY')
 def test_disabled_or_missing_scheduler_is_critical(self):
  for key,value in [('leaseOwned',False),('status','stopped'),('config',{'enabled':False})]:
   d=sample();d['research'][key]=value;self.assertEqual(h.assess(d,NOW)['status'],'CRITICAL')
 def test_unavailable_database_is_critical(self):
  d=sample();d['databases']['bets.sqlite3']['accessible']=False;self.assertEqual(h.assess(d,NOW)['status'],'CRITICAL')
 def test_disk_thresholds(self):
  d=sample();d['disk']['free']=1*1024**3;self.assertEqual(h.assess(d,NOW)['status'],'CRITICAL')
 def test_old_local_backup_is_critical(self):
  d=sample();d['backup']['createdAt']=(NOW-timedelta(hours=31)).isoformat();self.assertEqual(h.assess(d,NOW)['status'],'CRITICAL')
 def test_unavailable_offhost_is_visible_warning(self):
  d=sample();d['offhost']=None;self.assertEqual(h.assess(d,NOW)['status'],'WARNING')
 def test_stale_schedule_is_critical(self):
  d=sample();d['research']['lastScheduleSuccess']=(NOW-timedelta(minutes=31)).isoformat();self.assertEqual(h.assess(d,NOW)['status'],'CRITICAL')
 def test_frozen_or_settlement_failure_is_critical(self):
  d=sample();d['frozenArtifacts']['B']=False;self.assertEqual(h.assess(d,NOW)['status'],'CRITICAL')
  d=sample();d['settlement']['error']='fixture error';self.assertEqual(h.assess(d,NOW)['status'],'CRITICAL')
 def test_overdue_work_exhausted_retries_and_old_success(self):
  d=sample();d['research']['recent']=[{'id':'fixture','book':'fanduel','status':'retry','next_retry':(NOW-timedelta(minutes=11)).isoformat(),'request':{}}];self.assertEqual(h.assess(d,NOW)['status'],'CRITICAL')
  d['research']['recent']=[{'id':'fixture','book':'fanduel','status':'completed','finished_at':(NOW-timedelta(days=5)).isoformat(),'request':{}}];self.assertEqual(h.assess(d,NOW)['status'],'READY')
 def test_active_bad_sectors_are_critical(self):
  d=sample();d['smart']={'pending':1,'uncorrectable':0,'daemonActive':True,'sampleMtime':NOW.isoformat()};self.assertEqual(h.assess(d,NOW)['status'],'CRITICAL')
 def test_critical_and_recovery_journal_prefix_and_no_repeated_healthy_logs(self):
  with tempfile.TemporaryDirectory() as folder,patch.object(h,'STATE',Path(folder)):
   bad=sample();bad['serviceActive']=False
   with patch.object(h,'collect',return_value=bad),redirect_stdout(io.StringIO()) as stream:self.assertEqual(h.main(),1)
   self.assertIn('<3>COURTSIDE CRITICAL',stream.getvalue())
   with patch.object(h,'collect',return_value=sample()),redirect_stdout(io.StringIO()) as stream:self.assertEqual(h.main(),0)
   self.assertIn('<6>COURTSIDE READY',stream.getvalue())
   with patch.object(h,'collect',return_value=sample()),redirect_stdout(io.StringIO()) as stream:self.assertEqual(h.main(),0)
   self.assertEqual(stream.getvalue(),'')
if __name__=='__main__':unittest.main()

class MonitorCollectionTests(unittest.TestCase):
 def test_log_timeout_preserves_other_checks_and_larger_backup_inventory(self):
  import subprocess
  from types import SimpleNamespace
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);backups=root/'backups';generation=backups/'daily-1';generation.mkdir(parents=True);(generation/'COMPLETE').touch();(generation/'manifest.json').write_text(json.dumps({'createdAt':NOW.isoformat(),'databases':{n:{'integrity':'ok'} for n in (*h.CORE,'another.sqlite3')}}))
   def command(args):
    if args[0]=='journalctl':raise subprocess.TimeoutExpired(args,15)
    return SimpleNamespace(stdout='active')
   with patch.object(h,'ROOT',root),patch.object(h,'BACKUPS',backups),patch.object(h,'STATE',root),patch.object(h,'PINS',{}),patch.object(h,'command',side_effect=command),patch.object(h,'get',return_value={}):
    result=h.collect({},NOW)
   self.assertTrue(result['backup']['integrityVerified']);self.assertEqual(result['journalReadError'],'TimeoutExpired');self.assertTrue(result['serviceActive']);self.assertIn('disk',result)
 def test_unknown_log_coverage_is_a_warning(self):
  d=sample();d['journalReadError']='TimeoutExpired';result=h.assess(d,NOW);self.assertEqual(result['status'],'WARNING');self.assertTrue(any('log coverage' in w for w in result['warnings']))
