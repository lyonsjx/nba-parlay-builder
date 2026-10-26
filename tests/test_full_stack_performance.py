"""Performance changes preserve settlement evidence and revisioned module loading."""
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
from shadow_forecasts import ShadowStore,encode
from shadow_settlement import ShadowSettler
from web_assets import AppAssetHandler

NOW=datetime(2026,10,26,20,tzinfo=timezone.utc)

class SettlementBatchTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.store=ShadowStore(Path(self.temp.name)/'test.sqlite3')
  with self.store.connect() as db:
   for i in range(70):
    payload={'eligible':i!=69,'predictedAt':NOW.isoformat(),'legs':[{'id':str(i),'gameId':'0022600001','startsAt':(NOW+timedelta(hours=1)).isoformat()}],'immutableEvidence':{'model':'frozen','probability':.54321}}
    db.execute('INSERT INTO forecasts(id,identity,book,slate,predicted_at,eligible,payload) VALUES(?,?,?,?,?,?,?)',(str(i),str(i),'fanduel','2026-10-26',NOW.isoformat(),i!=69,encode(payload)))
 def tearDown(self):self.temp.cleanup()
 def read(self):
  with self.store.connect() as db:return [tuple(r) for r in db.execute('SELECT id,payload,state,settlement,checked_at FROM forecasts ORDER BY id')]
 def test_projection_is_exact_subset_of_full_records(self):
  keys=('id','eligible','predictedAt','legs','state','checkedAt')
  expected=[{k:r[k] for k in keys} for r in self.store.records() if r['eligible']]
  self.assertEqual(self.store.settlement_records(),expected)
 def test_batched_writes_preserve_payloads_and_correction_events(self):
  before={r[0]:r[1] for r in self.read()};values=[(str(i),{'status':'won','checkedAt':NOW.isoformat(),'sourceAt':'old','legs':[]}) for i in range(70)]
  trace=[];connect=self.store.connect
  from contextlib import contextmanager
  @contextmanager
  def tracked():
   with connect() as db:db.set_trace_callback(trace.append);yield db
  with patch.object(self.store,'connect',tracked):self.store.save_settlements(iter(values),NOW)
  self.assertEqual(sum(s=='BEGIN IMMEDIATE' for s in trace),3)
  self.assertEqual(sum(s=='COMMIT' for s in trace),3)
  self.assertEqual(before,{r[0]:r[1] for r in self.read()})
  self.store.save_settlements(((k,{**v,'sourceAt':'new','checkedAt':'later'}) for k,v in values),NOW+timedelta(minutes=4))
  self.store.save_settlement('0',{'status':'lost','legs':[]},NOW+timedelta(minutes=8))
  with self.store.connect() as db:
   self.assertEqual(db.execute('SELECT count(*) FROM settlement_events').fetchone()[0],71)
   self.assertEqual(db.execute('SELECT state FROM forecasts WHERE id="0"').fetchone()[0],'lost')
   self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
   self.assertEqual(db.execute('PRAGMA synchronous').fetchone()[0],2)
 def test_failed_chunk_rolls_back_without_losing_prior_chunks(self):
  with self.store.connect() as db:db.execute("CREATE TRIGGER reject_settlement BEFORE UPDATE ON forecasts WHEN NEW.id='34' BEGIN SELECT RAISE(ABORT,'fixture failure'); END")
  with self.assertRaisesRegex(sqlite3.IntegrityError,'fixture failure'):
   self.store.save_settlements(((str(i),{'status':'won','legs':[]}) for i in range(70)),NOW)
  with self.store.connect() as db:
   self.assertEqual(db.execute("SELECT count(*) FROM forecasts WHERE state='won'").fetchone()[0],32)
   self.assertEqual(db.execute('SELECT count(*) FROM settlement_events').fetchone()[0],32)
  # Recovery reuses identical evidence without duplicating the committed events.
  with self.store.connect() as db:db.execute('DROP TRIGGER reject_settlement')
  self.store.save_settlements(((str(i),{'status':'won','legs':[]}) for i in range(70)),NOW)
  with self.store.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM settlement_events').fetchone()[0],70)
 def test_settler_uses_projection_and_keeps_pregame_rows_untouched(self):
  with patch.object(self.store,'records',side_effect=AssertionError('full report payload read')):
   settler=ShadowSettler(self.store,lambda *_:self.fail('pregame provider call'));settler.run_once(NOW)
  self.assertIsNone(settler.status()['error']);self.assertTrue(all(r[2]=='pending' and r[4] is None for r in self.read()))

if __name__=='__main__':unittest.main()
