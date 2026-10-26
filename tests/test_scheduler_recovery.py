"""No databases, feeds, authoritative collectors or real wait times are used."""
import sqlite3,unittest
from types import SimpleNamespace
from unittest.mock import Mock
from research_scheduler import ResearchScheduler

def locked():return sqlite3.OperationalError('database is locked')

class BoundedStop:
 def __init__(self,waits=2):self.delays=[];self.limit=waits;self.stopped=False
 def is_set(self):return self.stopped
 def set(self):self.stopped=True
 def wait(self,delay):
  self.delays.append(delay)
  if len(self.delays)>=self.limit:self.stopped=True

class SchedulerRecoveryTests(unittest.TestCase):
 def make(self,waits=2):
  state=SimpleNamespace(settings=Mock(return_value={'config':{'tickSeconds':17}}),event=Mock(),release=Mock())
  pipeline=SimpleNamespace(checks=Mock(return_value={'verified':True}))
  scheduler=ResearchScheduler(state,pipeline);scheduler.stop_event=BoundedStop(waits)
  def ready():scheduler.health.update(status='running',error=None)
  scheduler.tick=Mock(side_effect=ready)
  self.addCleanup(scheduler.pool.shutdown,wait=False,cancel_futures=True)
  return scheduler,state,pipeline,ready
 def run_loop(self,scheduler):
  scheduler.start();scheduler.thread.join(timeout=2)
  self.assertFalse(scheduler.thread.is_alive())
 def test_tick_and_error_log_lock_do_not_terminate_retry_loop(self):
  scheduler,state,pipeline,ready=self.make();state.event.side_effect=locked()
  scheduler.tick.side_effect=[locked(),None]
  with self.assertLogs('research_scheduler',level='WARNING') as logs:self.run_loop(scheduler)
  self.assertEqual(scheduler.tick.call_count,2)
  self.assertEqual(scheduler.stop_event.delays,[30,17])
  self.assertEqual(scheduler.health['error'],'database is locked')
  state.release.assert_called_once_with(scheduler.owner)
  self.assertIn('diagnostic unavailable',logs.output[0])
 def test_config_read_failure_between_ticks_is_retried(self):
  scheduler,state,pipeline,ready=self.make()
  state.settings.side_effect=[{'config':{'tickSeconds':17}},locked(),{'config':{'tickSeconds':17}}]
  self.run_loop(scheduler)
  self.assertEqual(scheduler.tick.call_count,2)
  self.assertEqual(scheduler.stop_event.delays,[30,17])
  self.assertEqual(scheduler.health['status'],'running')
  self.assertIsNone(scheduler.health['error'])
 def test_startup_log_lock_retries_checks_before_any_tick(self):
  scheduler,state,pipeline,ready=self.make()
  pipeline.checks.side_effect=[locked(),{'verified':True}];state.event.side_effect=locked()
  with self.assertLogs('research_scheduler',level='WARNING'):self.run_loop(scheduler)
  self.assertEqual(pipeline.checks.call_count,2);self.assertEqual(scheduler.tick.call_count,1)
  self.assertEqual(scheduler.stop_event.delays,[60,17])
  self.assertEqual(scheduler.health['status'],'running');self.assertIsNone(scheduler.health['error'])
 def test_healthy_tick_keeps_configured_delay_and_does_not_log_failure(self):
  scheduler,state,pipeline,ready=self.make()
  self.run_loop(scheduler)
  self.assertEqual(scheduler.stop_event.delays,[17,17]);state.event.assert_not_called()
  state.release.assert_called_once_with(scheduler.owner)
 def test_failed_release_is_visible_and_does_not_spawn_another_owner(self):
  scheduler,state,pipeline,ready=self.make(waits=1)
  owner=scheduler.owner;state.release.side_effect=locked()
  self.run_loop(scheduler)
  self.assertEqual(scheduler.owner,owner);state.release.assert_called_once_with(owner)
  state.event.assert_called_once_with('release_error',{'error':'database is locked'})
  self.assertEqual(scheduler.health['status'],'degraded')
