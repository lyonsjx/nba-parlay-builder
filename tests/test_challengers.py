"""Isolated challenger guards, chronology, reproduction and registry boundaries."""
from pathlib import Path
from datetime import datetime,timezone,timedelta
from contextlib import closing
from unittest.mock import patch
import copy,json,tempfile,unittest,sqlite3,sys
import numpy as np
import challenger_data as data
import challenger_models as models
import challenger_evaluation as ev
import challenger_pipeline as pipeline
import challenger_runner as runner

def sample(n=1800,season=2024):
 rng=np.random.default_rng(99);days=np.array([(datetime(season,10,22)+timedelta(days=i%173)).date().isoformat() for i in range(n)]);p=rng.uniform(.72,.88,n);x=rng.normal(size=(n,2));y=(rng.random(n)<1/(1+np.exp(-(models.logit(p)+.2*x[:,0])))).astype(int)
 rows=[{'id':str(i),'date':d,'players':['p'+str(i%200)],'games':['g'+str(i%500)]} for i,d in enumerate(days)]
 return {'p':p,'y':y,'X':x,'date':days,'ids':np.array([str(i) for i in range(n)]),'rows':rows,'featureNames':['pregame_context','home'],'family':'individual','group':'PTS','legCount':np.ones(n,int)}

class PolicyTests(unittest.TestCase):
 def test_fixed_reservation_has_no_automatic_expiry(self):data.validate_policy(data.POLICY);self.assertEqual(data.POLICY['reservedFrom'],'2026-07-01');self.assertIsNone(data.POLICY['reservedUntil'])
 def test_changed_or_overlapping_periods_require_a_new_policy(self):
  for k,v in [('train',['2024-10-22','2026-10-23']),('selection',['2024-12-01','2025-02-14']),('reservedFrom','2027-07-01')]:
   p=copy.deepcopy(data.POLICY);p[k]=v;self.assertRaises(ValueError,data.validate_policy,p)
 def test_current_season_and_forecast_databases_are_not_supported_sources(self):
  for name in ('2026-27','data/forecasts.sqlite3','2023-24'):self.assertRaises(ValueError,data.individual,name,'PTS');self.assertRaises(ValueError,data.joint,name)
 def test_invalid_probability_and_outcomes_cannot_enter_training(self):
  for field,value in [('p',np.nan),('p',1.),('y',2),('X',np.inf)]:
   d=sample(100);d[field][0]=value;self.assertRaises(ValueError,data.validate,d)
 def test_duplicate_rows_cannot_inflate_evidence(self):
  d=sample(100);d['ids'][1]=d['ids'][0];self.assertRaises(ValueError,data.validate,d)
 def test_period_selection_excludes_boundary_and_future_rows(self):
  d=sample();t=data.period(d,data.POLICY['train']);v=data.period(d,data.POLICY['selection']);self.assertLess(max(t['date']),min(v['date']));self.assertTrue(set(t['ids']).isdisjoint(v['ids']))
 def test_insufficient_data_defers_training(self):self.assertFalse(data.evidence(sample(20),'training')['eligible'])
 def test_missing_outcome_diversity_is_insufficient(self):
  d=sample(6000);d['y'][:]=1;self.assertFalse(data.evidence(d,'training')['eligible'])
 def test_fixed_primary_ranges_do_not_use_candidate_probabilities(self):
  d=sample();np.testing.assert_array_equal(data.primary(d),(d['p']>=.7)&(d['p']<.9))
 def test_joint_primary_is_six_or_seven_legs(self):
  d=sample(8);d['family']='joint';d['legCount']=np.arange(2,10);self.assertEqual(data.primary(d).tolist(),[False,False,False,False,True,True,False,False])

class ModelTests(unittest.TestCase):
 def test_fit_is_deterministic_and_serializable(self):
  d=sample();a=models.fit(d,'structure',.01);b=models.fit(d,'structure',.01);self.assertEqual(a,b);np.testing.assert_array_equal(models.predict(a,d),models.predict(json.loads(json.dumps(a)),d))
 def test_evaluation_labels_cannot_change_predictions(self):
  d=sample();m=models.fit(d,'structure',.01);p=models.predict(m,d);d['y']=1-d['y'];np.testing.assert_array_equal(p,models.predict(m,d))
 def test_feature_schema_and_nonfinite_parameters_are_rejected(self):
  d=sample();m=models.fit(d,'structure',.1);d['featureNames'][0]='final_minutes';self.assertRaises(ValueError,models.predict,m,d);d=sample();m['scale'][0]=0;self.assertRaises(ValueError,models.predict,m,d)
 def test_baseline_correction_keeps_positive_monotone_slope(self):
  d=sample();m=models.fit(d,'calibration',.01);d['p']=np.linspace(.05,.99,len(d['p']));p=models.predict(m,d);self.assertTrue(np.all(np.diff(p)>0));self.assertGreaterEqual(1+m['coefficients'][1]/m['scale'][0],.05-1e-10)
 def test_unsupported_family_and_regularization_fail(self):
  d=sample();self.assertRaises(ValueError,models.fit,d,'unknown',.01);self.assertRaises(ValueError,models.fit,d,'structure',10)
 def test_joint_output_obeys_frechet_bounds(self):
  d=sample();d['family']='joint'
  for r in d['rows']:r['legs']=[{'probability':.8},{'probability':.8}]
  m=models.fit(d,'calibration',.01);p=models.predict(m,d);self.assertTrue(np.all((p>=.6-1e-12)&(p<=.8)))

class EvaluationTests(unittest.TestCase):
 def test_same_cohort_is_hashed_and_scored_for_both_models(self):
  d=sample();r=ev.evaluate(d,d['p']);self.assertEqual(r['overall']['baseline'],r['overall']['candidate']);self.assertEqual(r['overall']['brierDifference']['difference'],0);self.assertEqual(r['overall']['identicalCohortSha256'],data.digest(sorted(d['ids'].tolist())))
 def test_shared_player_overlap_is_transitive_across_dates_and_games(self):
  rows=[{'date':'2025-01-01','players':['a'],'games':['1']},{'date':'2025-02-01','players':['a','b'],'games':['2']},{'date':'2025-03-01','players':['b'],'games':['3']}];self.assertEqual(len(set(ev.components(rows))),1)
 def test_too_few_components_suppresses_confidence_interval(self):
  d=sample();r=ev.evaluate(d,d['p']);self.assertIsNone(r['primary']['brierDifference']['upper']);self.assertIn('withheld',r['primary']['brierDifference']['status'])
 def test_enough_independent_groups_bootstrap_is_reproducible(self):
  labels=np.repeat(np.arange(8),10);values=np.linspace(-.1,0,80);a=ev.grouped_interval(values,labels);b=ev.grouped_interval(values,labels);self.assertEqual(a,b);self.assertIsNotNone(a['upper'])
 def test_unpaired_and_invalid_predictions_fail(self):
  d=sample();self.assertRaises(ValueError,ev.evaluate,d,d['p'][:-1]);p=d['p'].copy();p[0]=np.nan;self.assertRaises(ValueError,ev.evaluate,d,p)
 def test_no_shadow_recommendation_without_grouped_evidence(self):
  d=sample();r=ev.evaluate(d,d['p']);gate=ev.shadow_gate({'evaluation':r});self.assertFalse(gate['recommendedForShadowReview']);self.assertFalse(gate['approvalGranted']);self.assertFalse(gate['activeShadowAdded']);self.assertFalse(gate['productionPromoted'])
 def test_even_a_passing_evidence_gate_never_grants_approval(self):
  c={'brierDifference':{'upper':-.001},'logLossDifference':{'upper':-.001},'baseline':{'ece':.01},'candidate':{'ece':.005}}
  gate=ev.shadow_gate({'evaluation':{'primaryEvidence':{'eligible':True},'primary':c}});self.assertTrue(gate['recommendedForShadowReview']);self.assertFalse(gate['approvalGranted']);self.assertFalse(gate['activeShadowAdded']);self.assertFalse(gate['productionPromoted'])

class RunnerTests(unittest.TestCase):
 def test_degraded_or_unowned_collector_blocks_jobs(self):
  for update in [{'status':'degraded'},{'activeJob':'busy'},{'leaseOwned':False},{'error':'offline'}]:self.assertTrue(runner.guard_status({'status':'running','activeJob':None,'leaseOwned':True,**update}))
 def test_missing_collector_health_fails_closed(self):self.assertTrue(runner.guard_status({}))
 def test_upcoming_or_invalid_windows_block_jobs(self):
  at=datetime(2026,10,24,tzinfo=timezone.utc)
  for window in [(at+timedelta(minutes=10)).isoformat(),'invalid']:
   self.assertTrue(runner.guard_status({'status':'running','leaseOwned':True,'nextWindow':window},at))
 def test_confirmed_idle_with_distant_window_is_eligible(self):
  at=datetime(2026,10,24,tzinfo=timezone.utc);self.assertEqual(runner.guard_status({'status':'running','leaseOwned':True,'nextWindow':(at+timedelta(hours=1)).isoformat()},at),[])
 def test_hoxbox_requires_enforced_cpu_and_memory_scope(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);cg=root/'cgroup';cg.write_text('0::/courtside-challenger-test.scope\n');scope=root/'courtside-challenger-test.scope';scope.mkdir();(scope/'cpu.max').write_text('25000 100000');(scope/'memory.max').write_text(str(1024**3));self.assertTrue(runner.scope_check(root,cg));(scope/'cpu.max').write_text('max 100000');self.assertFalse(runner.scope_check(root,cg));(scope/'cpu.max').write_text('25000 100000');(scope/'memory.max').write_text('max');self.assertFalse(runner.scope_check(root,cg))
 def test_guarded_failure_starts_no_worker(self):
  with tempfile.TemporaryDirectory() as tmp,patch.object(runner,'OUT',Path(tmp)),patch.object(runner,'preflight',return_value={'eligible':False,'reasons':['busy']}),patch.object(runner.subprocess,'Popen') as popen:
   r=runner.launch('unused');self.assertEqual(r['status'],'blocked');popen.assert_not_called()
 def test_worker_enforces_cpu_memory_file_and_blas_limits_before_import(self):
  with patch.object(runner.os,'setpriority') as priority,patch.object(runner.resource,'setrlimit') as cap,patch.object(runner.sys,'platform','linux'),patch.dict(runner.os.environ,{},clear=False):
   runner.limits();priority.assert_called_once_with(runner.os.PRIO_PROCESS,0,19);self.assertIn(unittest.mock.call(runner.resource.RLIMIT_CPU,(180,181)),cap.call_args_list);self.assertIn(unittest.mock.call(runner.resource.RLIMIT_AS,(2*1024**3,2*1024**3)),cap.call_args_list);self.assertEqual(runner.os.environ['OPENBLAS_NUM_THREADS'],'1')
 def test_single_job_lock_prevents_a_second_worker(self):
  with tempfile.TemporaryDirectory() as tmp,patch.object(runner,'OUT',Path(tmp)),patch.object(runner,'preflight') as guard:
   with (Path(tmp)/'job.lock').open('a+') as first:
    runner.fcntl.flock(first,runner.fcntl.LOCK_EX|runner.fcntl.LOCK_NB);self.assertRaises(ValueError,runner.launch,'unused');guard.assert_not_called()

class WorkflowTests(unittest.TestCase):
 def test_end_to_end_freeze_evaluation_registration_and_exact_reproduction(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);out=root/'reports/model-challengers';plan={'version':'fixture-v1','policy':data.POLICY,'coverage':{'PTS':{'training':{'eligible':True},'selection':{'eligible':True}}},'inputAndFrozenHashes':{},'codeHashes':{}}
   with patch.object(pipeline,'ROOT',root),patch.object(pipeline,'OUT',out),patch.object(pipeline,'load_plan',return_value=plan),patch.object(pipeline,'plan_check'),patch.object(pipeline,'groups',return_value=[('PTS','individual')]),patch.object(pipeline,'dataset',side_effect=lambda g,s:sample(4000,2024 if s=='2024-25' else 2025)):
    r=pipeline.run('fixture');folder=Path(r['run']);self.assertEqual(r['registeredResearchCandidates'],1);self.assertEqual(r['shadowCandidatesRecommended'],0);self.assertRaises(FileExistsError,pipeline.run,'fixture');self.assertEqual(pipeline.verify(folder)['status'],'passed');a=pipeline.register(folder);self.assertEqual(a,pipeline.register(folder));request=pipeline.review(folder,'PTS');self.assertFalse(request['approvalGranted']);self.assertFalse(request['readiness']['recommendedForShadowReview'])
    with closing(sqlite3.connect(out/'registry.sqlite3')) as db:self.assertEqual(db.execute('SELECT count(*) FROM model_registry').fetchone()[0],1)
    artifact=folder/'artifact-PTS.json';artifact.write_text('{}');self.assertRaises(ValueError,pipeline.verify,folder)
 def test_insufficient_data_produces_readiness_without_fitting(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);out=root/'reports/model-challengers';plan={'version':'empty-v1','policy':data.POLICY,'coverage':{'PTS':{'training':{'eligible':False},'selection':{'eligible':False}}},'inputAndFrozenHashes':{},'codeHashes':{}}
   with patch.object(pipeline,'ROOT',root),patch.object(pipeline,'OUT',out),patch.object(pipeline,'load_plan',return_value=plan),patch.object(pipeline,'plan_check'),patch.object(pipeline,'groups',return_value=[('PTS','individual')]),patch.object(pipeline,'fit') as fit:
    r=pipeline.run('fixture');self.assertEqual(r['status'],'readiness-only');self.assertEqual(r['registeredResearchCandidates'],0);fit.assert_not_called()
 def test_plan_checksum_prevents_silent_mutation(self):
  with tempfile.TemporaryDirectory() as tmp:
   path=Path(tmp)/'plan.json';path.write_text('{}');path.with_suffix('.sha256').write_text('wrong');self.assertRaises(ValueError,pipeline.load_plan,path)
 def test_saving_a_plan_or_artifact_never_overwrites(self):
  with tempfile.TemporaryDirectory() as tmp:
   path=Path(tmp)/'artifact.json';pipeline.write_new(path,{'frozen':1});self.assertRaises(FileExistsError,pipeline.write_new,path,{'frozen':2});self.assertEqual(json.loads(path.read_text()),{'frozen':1})
 def test_registry_validation_refuses_arbitrary_live_paths(self):
  self.assertRaises(ValueError,pipeline.register,Path('/tmp/arbitrary-live-models'))
if __name__=='__main__':unittest.main()
