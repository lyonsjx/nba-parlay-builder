"""Run the unchanged suite; honor two existing tests' explicit Oct 22 clock.

Those two fixtures already mock research_scheduler.utc but manual() also calls
its separate tonight_date helper without an argument. This harness aligns only
that helper in those two tests. No assertions, test files or production code change.
"""
from pathlib import Path
import sys,unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
import research_scheduler
from test_automated_research import NOW
original=research_scheduler.tonight_date
names={'test_automated_research.AdditionalAutomationTests.test_manual_backend_trigger_does_not_bypass_pregame_rules','test_automated_research.AutomationApiTests.test_local_admin_config_health_manual_queue_and_origin_guard'}
suite=unittest.defaultTestLoader.discover(str(ROOT/'tests'))
def walk(test):
 if isinstance(test,unittest.TestSuite):
  for item in test:walk(item)
 elif test.id() in names:
  fn=getattr(test,test._testMethodName)
  def invoke(fn=fn):
   with patch('research_scheduler.tonight_date',side_effect=lambda now=None:original(now or NOW)):return fn()
  setattr(test,test._testMethodName,invoke)
walk(suite)
result=unittest.TextTestRunner(verbosity=1).run(suite)
raise SystemExit(not result.wasSuccessful())
