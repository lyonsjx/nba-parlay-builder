"""Real subprocess transport checks, independent of paid feeds or scheduler."""
import hashlib,json,os,shutil,tempfile,time,unittest
from pathlib import Path
import selected_game_worker as worker

class WorkerTransportTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
 def child(self,body):
  path=self.root/'child'
  path.write_text('#!'+shutil.which('python3')+'\nimport sys,json,time,os\nsys.stdin.buffer.read()\n'+body+'\n');path.chmod(0o700);return str(path)
 def solve(self,body,remaining=2,cancel=lambda:False):
  return worker.solve([],{},self.child(body),remaining,cancel)
 def test_current_protocol_and_legacy_child(self):
  payload={'status':'completed','primary':None,'search':{'proven':True}}
  body='print(json.dumps('+repr({'type':'result','result':payload})+'),flush=True)'
  self.assertEqual(self.solve(body),payload)
  self.assertEqual(self.solve('sys.stdout.write('+repr(json.dumps(payload))+')'),payload)
 def test_hard_wall_preserves_large_checkpoint_without_proof(self):
  payload={'status':'completed','primary':{'id':'feasible','padding':'x'*200000},'search':{'proven':True},'thresholdResults':[{'proven':True}]}
  started=time.monotonic()
  result=self.solve('print(json.dumps('+repr({'type':'checkpoint','result':payload})+'),flush=True)\ntime.sleep(5)',remaining=.4)
  self.assertLess(time.monotonic()-started,2)
  self.assertEqual(result['primary'],payload['primary']);self.assertEqual(result['status'],'timed-out')
  self.assertTrue(result['search']['checkpointUsed']);self.assertTrue(result['search']['timedOut']);self.assertFalse(result['search']['proven']);self.assertFalse(result['thresholdResults'][0]['proven'])
 def test_no_checkpoint_is_a_timeout(self):
  with self.assertRaisesRegex(TimeoutError,'could not prepare'):
   self.solve('time.sleep(5)',remaining=.2)
 def test_large_input_survives_slow_reader_and_simultaneous_output(self):
  # Production Python 3.12 loses pending stdin on a repeated communicate(None)
  # after its first timeout. Force that boundary without relying on host speed.
  rows=[{'padding':'x'*800000}];settings={'book':'fanduel'}
  raw=worker.encode({'rows':rows,'settings':settings}).encode()
  payload={'primary':None,'search':{'proven':False},'padding':'y'*200000}
  child=self.root/'slow-reader'
  child.write_text('#!'+shutil.which('python3')+'\nimport sys,time,json,hashlib\n'
   +'print(json.dumps('+repr({'type':'checkpoint','result':payload})+'),flush=True)\n'
   +'sys.stderr.write("diagnostic"*10000);sys.stderr.flush()\ntime.sleep(.3)\n'
   +'raw=sys.stdin.buffer.read()\nprint(json.dumps({"type":"result","result":{"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw)}}),flush=True)\n')
  child.chmod(0o700)
  result=worker.solve(rows,settings,str(child),3,lambda:False)
  self.assertEqual(result,{'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)})
 def test_cancellation_while_child_has_not_consumed_large_input(self):
  marker=self.root/'started';child=self.root/'blocked-reader'
  child.write_text('#!'+shutil.which('python3')+'\nimport time\nopen('+repr(str(marker))+',"w").close()\ntime.sleep(5)\n');child.chmod(0o700)
  start=time.monotonic()
  with self.assertRaises(BlockingIOError):worker.solve([{'padding':'x'*800000}],{},str(child),3,marker.exists)
  self.assertLess(time.monotonic()-start,2)
 def test_selection_cancellation_discards_even_a_valid_checkpoint(self):
  marker=self.root/'emitted'
  body='print(json.dumps({"type":"checkpoint","result":{"search":{},"primary":{"id":"old"}}}),flush=True)\nopen('+repr(str(marker))+',"w").close()\ntime.sleep(5)'
  with self.assertRaises(BlockingIOError):self.solve(body,cancel=marker.exists)
 def test_child_failure_is_not_masked_by_checkpoint(self):
  with self.assertRaisesRegex(RuntimeError,'optimizer failed'):
   self.solve('print(json.dumps({"type":"checkpoint","result":{"search":{}}}),flush=True)\nsys.exit(3)')
 def test_malformed_protocol_is_rejected(self):
  with self.assertRaisesRegex(RuntimeError,'Unknown optimizer'):
   self.solve('print(json.dumps({"type":"wrong"}),flush=True)')
  with self.assertRaises(json.JSONDecodeError):self.solve('print("not json",flush=True)')
 def test_output_and_input_limits(self):
  with self.assertRaisesRegex(RuntimeError,'exceeds 16MiB'):
   self.solve('sys.stdout.write("x"*(16*1024*1024+1)+"\\n")')
  with self.assertRaisesRegex(ValueError,'snapshot exceeds'):
   worker.solve([{'large':'x'*(16*1024*1024)}],{},'unused',1,lambda:False)
 def test_real_node_returns_current_completed_protocol(self):
  self.assertIsNotNone(shutil.which('node'))
  result=worker.solve([],{'book':'fanduel','gameId':'0022600117','now':1792893600000,'maxRuntimeMs':100},shutil.which('node'),3,lambda:False)
  self.assertEqual(result['status'],'no-valid-ticket');self.assertTrue(result['search']['proven'])

if __name__=='__main__':unittest.main()
