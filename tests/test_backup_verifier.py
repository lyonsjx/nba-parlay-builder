import importlib.util,json,sqlite3,tempfile,unittest,hashlib
from pathlib import Path
spec=importlib.util.spec_from_file_location('backup_verifier',Path(__file__).resolve().parents[1]/'ops/verify_backup.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class BackupTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);(self.root/'COMPLETE').write_text('complete');self.manifest={'createdAt':'2026-10-25T00:00:00Z','databases':{},'files':{}}
  for name in sorted(m.REQUIRED|{'new_feature.sqlite3'}):
   with sqlite3.connect(self.root/name) as db:db.execute('CREATE TABLE example(id INTEGER)');db.execute('INSERT INTO example VALUES(1)')
   self.manifest['databases'][name]={'integrity':'ok','tables':{'example':1}}
  self.save()
 def save(self):(self.root/'manifest.json').write_text(json.dumps(self.manifest))
 def test_new_databases_are_validated_instead_of_rejected(self):self.assertEqual(len(m.verify(self.root)['databases']),4)
 def test_bad_additional_database_inventory_is_rejected(self):
  self.manifest['databases']['new_feature.sqlite3']['tables']['example']=2;self.save()
  with self.assertRaises(AssertionError):m.verify(self.root)
 def test_core_databases_cannot_disappear(self):
  del self.manifest['databases']['bets.sqlite3'];self.save()
  with self.assertRaises(AssertionError):m.verify(self.root)
 def test_traversal_and_outstanding_wal_are_rejected(self):
  self.manifest['databases']['../other.sqlite3']={'integrity':'ok','tables':{}};self.save()
  with self.assertRaises(AssertionError):m.verify(self.root)
  del self.manifest['databases']['../other.sqlite3'];self.save();(self.root/'bets.sqlite3-wal').write_bytes(b'uncommitted')
  with self.assertRaises(AssertionError):m.verify(self.root)
if __name__=='__main__':unittest.main()
