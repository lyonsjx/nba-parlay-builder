import sys,copy,unittest,json,importlib.util
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
def load(name,file):
 spec=importlib.util.spec_from_file_location(name,ROOT/'reports/time-to-milestone'/file);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
T=load('ttm_outcomes','ttm.py');M=load('ttm_models','model.py')
from test_courtside_replay import raw,box,GID

def evidence():
 b=box()
 for side in ['awayTeam','homeTeam']:
  for p in b['boxScoreTraditional'][side]['players']:p['statistics']['minutes']='30:00'
 return dict(box=b,pbp=raw(),fetchedAt='2026-10-25T10:00:00Z')
META=dict(gameId=GID,date='2026-10-24',season='2026-27',phase='descriptive-only')
GRID={'PTS':(3,5),'REB':(1,2),'AST':(1,2),'FG3M':(1,2)}
class TimingTests(unittest.TestCase):
 def rows(self,e=None):return T.reconstruct(META,e or evidence(),GRID)
 def row(self,rows,metric='PTS',target=3,pid='101'):return next(r for r in rows if r['metric']==metric and r['threshold']==target and r['playerId']==pid)
 def test_exact_completion_clock_and_margin(self):
  r=self.row(self.rows());self.assertEqual(r['firstCompletionClock'],'PT11M00.00S');self.assertEqual(r['actualElapsedGameMinutes'],1);self.assertEqual(r['thresholdMargin'],0);self.assertEqual(r['timeRemainingInCompletedGame'],47)
 def test_misses_are_censored_not_given_fake_completion(self):
  r=self.row(self.rows(),target=5);self.assertEqual(r['finalHit'],0);self.assertIsNone(r['firstCompletionClock']);self.assertIsNone(r['actualElapsedGameMinutes']);self.assertEqual(r['rightCensoredAtGameEnd'],48);self.assertEqual(r['checkpointOutcomes'],[0]*7)
 def test_missing_events_are_not_statistical_misses(self):
  e=evidence();e.pop('pbp');r=self.row(self.rows(e));self.assertEqual(r['finalHit'],1);self.assertEqual(r['dataQuality'],'missing-event-data');self.assertFalse(r['timingEligible']);self.assertIsNone(r['rightCensoredAtGameEnd']);self.assertEqual(r['checkpointOutcomes'],[None]*7)
 def test_dnp_is_not_a_loss(self):
  e=evidence();p=e['box']['boxScoreTraditional']['awayTeam']['players'][0];p['statistics']['minutes']='';p['comment']='DNP - Coach Decision';r=self.row(self.rows(e));self.assertEqual(r['dataQuality'],'dnp');self.assertIsNone(r['finalHit'])
 def test_unknown_participation_is_not_inferred_from_zero_box(self):
  e=evidence();e['box']['boxScoreTraditional']['awayTeam']['players'][0]['statistics']['minutes']='';r=self.row(self.rows(e));self.assertEqual(r['dataQuality'],'participation-unverified');self.assertIsNone(r['finalHit'])
 def test_overtime_has_actual_duration_and_normalized_time(self):
  e=evidence();e['pbp']=raw(True);r=self.row(self.rows(e));self.assertTrue(r['overtime']);self.assertEqual(r['observedGameEndMinutes'],53);self.assertAlmostEqual(r['regulationEquivalentElapsedMinutes'],48/53);self.assertEqual(T.elapsed({'period':6,'clock':'PT01M00.00S'}),57)
 def test_period_only_has_interval_no_invented_clock(self):
  from courtside_replay import event_frames
  e=evidence();frames,_,_,_=event_frames(e['pbp'],e['box'],GID);e.pop('pbp');e['quarters']={'gameId':GID,'source':'nba_api BoxScoreTraditionalV3 periods','periods':[{'period':f['period'],'values':f['values'],'score':f['score']} for f in frames if f['kind']=='period']};r=self.row(self.rows(e));self.assertEqual(r['completionIntervalMinutes'],[0,12]);self.assertIsNone(r['firstCompletionClock']);self.assertFalse(r['exactTiming']);self.assertEqual(r['checkpointOutcomes'][0],1)
 def test_conditional_median_keeps_misses_in_unconditional_curve(self):
  rows=[r for r in self.rows() if r['metric']=='PTS' and r['threshold']==3];d=T.describe(rows);self.assertEqual(d['n'],2);self.assertEqual(d['hits'],1);self.assertEqual(d['finalHitRate'],.5);self.assertEqual(d['medianCompletionMinutesConditionalOnHit'],1);self.assertEqual(d['checkpointRatesAllEligible']['Halftime'],.5)
 def test_ticket_completion_uses_latest_required_time_not_independence(self):
  rows=self.rows();legs=[{'gameId':GID,'playerId':'101','metric':'PTS','threshold':3},{'gameId':GID,'playerId':'101','metric':'REB','threshold':1}];r=T.ticket_time(legs,rows);self.assertEqual(r['completionMinutes'],2);self.assertEqual(r['status'],'completed')
 def test_losing_ticket_never_completed(self):
  r=T.ticket_time([{'gameId':GID,'playerId':'101','metric':'PTS','threshold':5}],self.rows());self.assertIsNone(r['completionMinutes']);self.assertEqual(r['finalHit'],0)
 def test_same_game_enforced(self):
  with self.assertRaises(ValueError):T.ticket_time([{'gameId':'a'},{'gameId':'b'}],[])
 def test_future_ot_duration_not_a_model_feature(self):
  text=(ROOT/'reports/time-to-milestone/run.py').read_text();line=next(l for l in text.splitlines() if l.startswith('FEATURES='));self.assertNotIn('actualElapsed',line);self.assertNotIn('overtime',line);self.assertNotIn('observedGameEnd',line);self.assertIn("if g['date']>='2026-07-01':raise",text)

class TimingModelTests(unittest.TestCase):
 def test_multitask_gradient_matches_finite_differences(self):
  rng=np.random.default_rng(4);X=np.column_stack([np.ones(8),rng.normal(size=(8,2))]);p=np.full(8,.7);y=np.array([1,0,1,1,0,1,0,1.]);t=np.array([8,1e9,20,46,1e9,50,1e9,30]);Z=((t[:,None]<=M.CHECKPOINTS)&(y[:,None]==1)).astype(float);theta=rng.normal(0,.1,X.shape[1]*9)
  value,gradient=M.objective(theta,X,p,y,Z,.5)
  for i in range(len(theta)):
   q=theta.copy();q[i]+=1e-5;a=M.objective(q,X,p,y,Z,.5)[0];q[i]-=2e-5;b=M.objective(q,X,p,y,Z,.5)[0];self.assertAlmostEqual(gradient[i],(a-b)/2e-5,places=5)
 def test_cdf_nondecreasing_and_bounded_by_final_probability(self):
  rng=np.random.default_rng(5);X=np.column_stack([np.ones(200),rng.normal(size=(200,2))]);p=np.full(200,.7);y=(rng.random(200)<.7).astype(float);t=np.where(y,rng.uniform(1,53,200),1e9);model=M.train(X,p,y,t,.5,steps=10);a,F=M.predict(model,X,p);self.assertTrue(np.all(np.diff(F,axis=1)>=0));self.assertTrue(np.all(F<=a[:,None]));self.assertTrue(np.all((F>=0)&(F<=1)))
 def test_reproducible_fit_and_grouped_uncertainty(self):
  X=np.ones((100,1));p=np.full(100,.8);y=np.tile([1.,1.,1.,0.],25);t=np.where(y,24,1e9);a=M.train(X,p,y,t,0,steps=5);b=M.train(X,p,y,t,0,steps=5);self.assertEqual(a,b);r=M.paired(y,p,p,np.array(['2025-03-'+str(i%5) for i in range(100)]));self.assertEqual(r['dates'],5);self.assertEqual(r['brier95'],[0,0])
 def test_final_only_loss_does_not_penalize_late_hits(self):
  X=np.ones((2,1));p=np.full(2,.8);y=np.ones(2);theta=np.zeros(9);early=np.ones((2,7));late=np.zeros((2,7));late[:,-1]=1
  a,ga=M.objective(theta,X,p,y,early,0);b,gb=M.objective(theta,X,p,y,late,0)
  self.assertEqual(a,b);np.testing.assert_allclose(ga,gb)
  self.assertNotEqual(M.objective(theta,X,p,y,early,.5)[0],M.objective(theta,X,p,y,late,.5)[0])


class DescriptiveIntegrationTests(unittest.TestCase):
 def test_runtime_reuses_frozen_reconstruction_semantics(self):
  import milestone_timing as runtime
  self.assertEqual(runtime.reconstruct(META,evidence(),GRID),T.reconstruct(META,evidence(),GRID))
 def test_score_is_conditional_not_a_success_probability_and_requires_evidence(self):
  from milestone_timing import sweat_score
  rows=T.reconstruct(META,evidence(),GRID);self.assertIsNone(sweat_score(rows)['score'])
  selected=[]
  for i in range(12):
   r=copy.deepcopy(rows[0]);r.update(gameId=str(i),date='2025-01-'+str(i+1).zfill(2),actualElapsedGameMinutes=24,finalHit=1,exactTiming=True);selected.append(r)
  a=sweat_score(selected);self.assertEqual(a['score'],50);self.assertEqual(a['gameDateBootstrap95'],[50,50]);self.assertEqual(a,sweat_score(selected+selected))
  selected[-1].update(actualElapsedGameMinutes=53);self.assertLessEqual(sweat_score(selected)['score'],100)
 def test_ticket_last_leg_and_unknown_joint_forecasts(self):
  from milestone_timing import ticket_comfort
  legs=[{'gameId':GID,'playerId':'101','metric':'PTS','threshold':3},{'gameId':GID,'playerId':'101','metric':'REB','threshold':1}]
  r=ticket_comfort(legs,T.reconstruct(META,evidence(),GRID));self.assertEqual(r['lastCompletingLegs'][0]['metric'],'REB');self.assertIsNone(r['finalProbability']);self.assertIsNone(r['earlyCompletionProbability']);self.assertEqual(r['completionMinutes'],2)
 def service(self,folder):
  import sqlite3
  from courtside_replay import GameReplay
  from timing_service import TimingService
  root=Path(folder);(root/'data').mkdir(exist_ok=True)
  with sqlite3.connect(root/'data/postgame_diagnostics.sqlite3') as db:db.execute('CREATE TABLE pg_meta(key TEXT PRIMARY KEY,payload TEXT)')
  from test_courtside_replay import ticket,official
  replay=GameReplay(root,lambda:[ticket()],clock=lambda:1793000000)
  final=official();final['players']['102']={'statistics':box()['boxScoreTraditional']['homeTeam']['players'][0]['statistics']}
  replay.final=lambda _:final
  return TimingService(root,replay)
 def test_cache_uses_strict_cutoff_and_preserves_revisions(self):
  import tempfile,sqlite3
  with tempfile.TemporaryDirectory() as folder:
   s=self.service(folder);e=evidence();e['hash']='first';s.replay.store.put(GID,e);s.derive(GID)
   d=s.report('101','PTS','2026-10-25');self.assertTrue(any(r['n'] for r in d['profiles']));self.assertFalse(any(r['n'] for r in s.report('101','PTS','2026-10-24')['profiles']))
   e['hash']='second';s.replay.store.put(GID,e);s.derive(GID)
   with sqlite3.connect(s.path) as db:self.assertEqual(db.execute("SELECT count(*) FROM pg_meta WHERE key LIKE 'milestone-timing:v2:"+GID+":%'").fetchone()[0],2)
   s.replay.pool.shutdown()
 def test_final_official_disagreement_withholds_timing_not_edits_settlement(self):
  import tempfile
  with tempfile.TemporaryDirectory() as folder:
   s=self.service(folder);e=evidence();e['hash']='first';s.replay.store.put(GID,e)
   final=s.replay.final(GID);final['players']['101']['statistics']['points']=4;s.replay.final=lambda _:final;s.derive(GID)
   r=next(r for r in s.get(GID)['rows'] if r['playerId']=='101' and r['metric']=='PTS');self.assertFalse(r['exactTiming']);self.assertIsNone(r['finalHit']);self.assertEqual(s.replay.tickets()[0]['settlement']['status'],'lost');s.replay.pool.shutdown()
 def test_collector_is_bounded_shared_and_deduplicated(self):
  import tempfile
  from concurrent.futures import Future
  with tempfile.TemporaryDirectory() as folder:
   s=self.service(folder);s.replay.pool.shutdown();jobs=[]
   class Pool:
    def submit(self,*args):jobs.append(args);return Future()
   s.replay.pool=Pool();r=s.collect();self.assertEqual(r['maxGames'],1);self.assertEqual(len(jobs),1);self.assertEqual(s.collect()['status'],'deferred');self.assertEqual(len(jobs),1)
 def test_no_inference_or_wager_mutation_in_timing_adapter(self):
  text=(ROOT/'timing_service.py').read_text()+(ROOT/'timing_http.py').read_text()
  for disallowed in ['ModelRegistry(','.settle(','.train(','.grade(','.save_bet(']:self.assertNotIn(disallowed,text)
 def test_browser_has_no_ticket_modification_or_independence_timing_claim(self):
  text=(ROOT/'web/milestone-timing.js').read_text();self.assertNotIn("method:'POST'",text);self.assertIn('Final and early-completion forecasts: unavailable',text);self.assertIn('conditional on success',text)


class TimingCohortTests(unittest.TestCase):
 def test_partial_ticket_seed_does_not_bias_adjacent_threshold_samples(self):
  import tempfile
  with tempfile.TemporaryDirectory() as folder:
   helper=DescriptiveIntegrationTests();s=helper.service(folder)
   seed=s.root/'web/timing-assets';seed.mkdir(parents=True)
   partial=T.reconstruct(META,evidence(),GRID)[0]
   (seed/'recorded.json').write_text(json.dumps({'games':{GID:{'ticketOnly':True,'rows':[partial]}}}))
   self.assertTrue(s.get(GID)['rows']);self.assertFalse(s.source_rows('101'));s.replay.pool.shutdown()
 def test_runtime_correction_and_duplicate_protections_are_shared_with_replay(self):
  from milestone_timing import reconstruct
  e=evidence();e['pbp']['game']['actions'].append({**e['pbp']['game']['actions'][1],'description':'conflicting duplicate revision'})
  rs=reconstruct(META,e,GRID);self.assertFalse(any(r['exactTiming'] for r in rs));self.assertTrue(any(r['finalHit']==1 for r in rs));self.assertTrue(all(r['actualElapsedGameMinutes'] is None for r in rs))


class TimingRecoveryTests(unittest.TestCase):
 def test_official_only_correction_has_distinct_vintage_and_queues_cached_reconciliation(self):
  import tempfile,sqlite3
  from live_tracker import stamp
  from concurrent.futures import Future
  with tempfile.TemporaryDirectory() as folder:
   s=DescriptiveIntegrationTests().service(folder);e=evidence();e.update(hash='unchanged-event-feed',fetchedAt=stamp(s.replay.clock()));s.replay.store.put(GID,e);s.derive(GID);first=s.get(GID)
   final=s.replay.final(GID);final['players']['101']['statistics']['points']=4;s.replay.final=lambda _:final
   s.replay.pool.shutdown();jobs=[]
   class Pool:
    def submit(self,*args):jobs.append(args);return Future()
   s.replay.pool=Pool();queued=s.collect();self.assertEqual(queued['status'],'queued');self.assertFalse(queued['providerFetch']);jobs[0][0]()
   revised=s.get(GID);self.assertEqual(first['eventSourceHash'],revised['eventSourceHash']);self.assertNotEqual(first['officialSourceHash'],revised['officialSourceHash']);self.assertNotEqual(first['sourceHash'],revised['sourceHash'])
   self.assertEqual(first['officialSnapshot']['totals']['101']['points'],3);self.assertEqual(revised['officialSnapshot']['totals']['101']['points'],4)
   from courtside_replay import digest
   self.assertEqual(digest(first['officialSnapshot']),first['officialSourceHash']);self.assertEqual(digest(revised['officialSnapshot']),revised['officialSourceHash'])
   self.assertTrue(any(r['dataQuality']=='official-reconciliation-review' for r in revised['rows']))
   with sqlite3.connect(s.path) as db:
    old=json.loads(db.execute('SELECT payload FROM pg_meta WHERE key=?',('milestone-timing:v2:'+GID+':'+first['sourceHash'],)).fetchone()[0]);self.assertEqual(old,first)
    self.assertEqual(db.execute("SELECT count(*) FROM pg_meta WHERE key LIKE 'milestone-timing:v2:"+GID+":%'").fetchone()[0],2)
   final['fetchedAt']='2026-10-25T23:59:00Z';self.assertEqual(s.collect()['status'],'current');self.assertEqual(len(jobs),1)
 def test_failed_provider_never_becomes_healthy_collection(self):
  import tempfile
  with tempfile.TemporaryDirectory() as folder:
   s=DescriptiveIntegrationTests().service(folder);s.replay.pool.shutdown();jobs=[]
   class Pool:
    def submit(self,*args):jobs.append(args)
   s.replay.pool=Pool()
   def fail(_):raise OSError('fixture unavailable')
   s.replay.loader=fail;self.assertEqual(s.collect()['status'],'queued');jobs[0][0]()
   self.assertEqual(s.health['status'],'unavailable');self.assertFalse(s.get(GID).get('rows'));self.assertFalse(s.replay.pending)


class PostgameOperationalGateTests(unittest.TestCase):
 def test_market_coverage_degradation_is_not_scheduler_execution_health(self):
  import tempfile,io
  from unittest.mock import patch
  from postgame_runner import idle_guard
  from datetime import datetime,timezone,timedelta
  now=datetime(2026,10,25,12,tzinfo=timezone.utc)
  operations={'status':'running','error':None,'leaseOwned':True,'activeJob':None,'nextWindow':(now+timedelta(minutes=20)).isoformat()}
  with tempfile.TemporaryDirectory() as folder:
   for status,expected in [(operations,True),({**operations,'status':'unknown'},False),({**operations,'error':'fixture failure'},False),({**operations,'leaseOwned':False},False),({**operations,'activeJob':'busy'},False)]:
    payload={'operations':status,'dataQuality':{'status':'degraded'}}
    with patch('postgame_runner.urllib.request.urlopen',return_value=io.BytesIO(json.dumps(payload).encode())) as fetch:
     self.assertEqual(idle_guard(folder,now)['allowed'],expected)
     self.assertIn('/api/insights',fetch.call_args.args[0])
