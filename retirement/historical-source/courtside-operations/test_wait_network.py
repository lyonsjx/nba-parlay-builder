import unittest,io
from contextlib import redirect_stdout
import wait_network as n
class WaitTests(unittest.TestCase):
 def test_ready_network_returns_immediately(self):
  with redirect_stdout(io.StringIO()) as out:self.assertTrue(n.wait(lambda:True,seconds=0))
  self.assertIn('network ready',out.getvalue())
 def test_offline_network_does_not_prevent_application_start_forever(self):
  with redirect_stdout(io.StringIO()) as out:self.assertFalse(n.wait(lambda:False,seconds=0))
  self.assertIn('existing schedule/feed retries',out.getvalue())
if __name__=='__main__':unittest.main()
