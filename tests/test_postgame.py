from playground_audit import before_playground
"""Isolated diagnostics tests. Real source stores in temporary databases only."""
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime,timedelta,timezone
from copy import deepcopy
from unittest.mock import patch
import json,hashlib,sqlite3,unittest
from postgame_diagnostics import Diagnostics,Sources,build_record,stats,calibration,exposure,minutes,connection,digest
from postgame_runner import idle_guard
from betlog import BetStore,grade_ticket
from shadow_forecasts import ShadowStore
from forecast_log import ForecastStore
from test_forecast_log import selection,NOW
from test_shadow import final

class Fixture:
 def __init__(self,root,n=3):
  self.root=Path(root);self.bets=BetStore(self.root/'data/bets.sqlite3');self.pilot=ShadowStore(self.root/'data/shadow_forecasts.sqlite3');self.exact=ShadowStore(self.root/'data/exact_shadow.sqlite3');self.forecasts=ForecastStore(self.root/'data/forecasts.sqlite3');self.legs=[]
  for i in range(n):
   metric=['PTS','REB','AST'][i%3];threshold={'PTS':20,'REB':6,'AST':4}[metric];l=selection(book='fanduel',playerId=str(100+i),name='Test Player '+str(i),metric=metric,threshold=threshold,american=-200,decimal=1.5,team='DEN');l['id']=''+l['gameId']+':'+l['playerId']+':'+metric+':'+str(threshold);l['recommendation'].update(priorWeight=80,currentWeight=20,effectiveGames=20,priorMinutes=30,currentMinutes=31,evidence='Moderate');self.legs.append(l)
  self.forecasts.record(self.legs,NOW);self.data={'requestId':'00000000-0000-4000-8000-000000000001','legs':self.legs,'stake':25,'boostPercent':30,'quotedAmerican':'+775'};self.ticket=self.bets.create(self.data);self.boxes=final(self.legs)
  for box in self.boxes.values():
   for player in box['players'].values():player['statistics']['minutes']='30:00'
  self.engine=Diagnostics(self.root)
 def grade(self,miss=(),dnp=(),missing=()):
  boxes=deepcopy(self.boxes)
  fields={'PTS':'points','REB':'reboundsTotal','AST':'assists','FG3M':'threePointersMade'}
  for i,l in enumerate(self.legs):
   p=boxes[l['gameId']]['players'][l['playerId']]
   if i in miss:p['statistics'][fields[l['metric']]]=l['threshold']-1
   if i in dnp:p['played']=False
   if i in missing:p['statistics'].pop(fields[l['metric']])
  for box in boxes.values():self.pilot.save_game(box,NOW+timedelta(days=1))
  self.bets.save_result(self.ticket['id'],grade_ticket(self.ticket,boxes,(NOW+timedelta(days=1)).isoformat()));return boxes
 def run(self):
  for _ in range(5):
   self.engine.tick(batch=64,budget=15)
   with connection(self.engine.path) as db:n=db.execute('SELECT count(*) FROM pg_queue').fetchone()[0]
   if not n:break
  return self.record()
 def record(self):
  with connection(self.engine.path) as db:r=db.execute("SELECT payload FROM pg_latest WHERE kind='wager'").fetchone()
  return json.loads(r[0]) if r else None
 def exact_minutes(self,at=NOW,committed=None):
  committed=committed or at+timedelta(seconds=1);legs=deepcopy(self.legs);payload={'id':'exact-fixture','book':'fanduel','slate':'2026-10-22','eligible':True,'predictedAt':at.isoformat(),'settings':{},'legs':legs,'baseline':{'modelId':'season-blend-v1','probability':.75**len(legs)},'challenger':{'status':'available','modelId':'minutes-role-offset-v1','probability':.7**len(legs),'legs':[{'legId':l['id'],'modelId':'minutes-role-offset-v1','status':'available','context':{'projectedMinutes':32,'minutesSD':3,'roleChanged':False}} for l in legs]}}
  receipt={'eligible':True,'committedAt':committed.isoformat()}
  with self.exact.connect() as db:
   db.execute('INSERT INTO forecasts(id,identity,book,slate,predicted_at,eligible,payload) VALUES(?,?,?,?,?,?,?)',('exact-fixture','fixture','fanduel','2026-10-22',at.isoformat(),1,json.dumps(payload)))
   db.execute('INSERT INTO pilot_commits VALUES(?,?,?,?,?)',('exact-fixture',committed.isoformat(),legs[0]['startsAt'],1,json.dumps(receipt)))

class PostgameTests(unittest.TestCase):
 def setUp(self):self.tmp=TemporaryDirectory();self.f=Fixture(self.tmp.name)
 def tearDown(self):self.tmp.cleanup()
 def test_winning_ticket_counts_and_unconfirmed_payout(self):
  self.f.grade();r=self.f.run();self.assertEqual(r['outcome'],'won');self.assertEqual((r['wonLegs'],r['missedLegs']),(3,0));self.assertIsNone(r['nearMiss']);self.assertIsNone(r['confirmedPayout']);self.assertIsNone(r['confirmedProfit']);self.assertEqual(r['quotedPotentialReturn'],276.88);self.assertFalse(r['researchOnly'])
 def test_one_leg_miss_keeps_positive_shortfall_unit_and_probability(self):
  self.f.grade(miss=(0,));r=self.f.run();l=r['legs'][0];self.assertEqual(r['nearMiss'],1);self.assertEqual((l['actual'],l['shortfall'],l['shortfallUnit']),(19,1,'PTS'));self.assertEqual(l['probability'],.75);self.assertIsNone(l['normalizedShortfall']);self.assertIsNone(l['tailProbability']);self.assertIn('binary',l['normalizationReason']);self.assertEqual(l['diagnosis']['classification'],'Expected statistical variation')
 def test_two_misses_and_different_units_do_not_share_normalized_scale(self):
  self.f.grade(miss=(0,1));r=self.f.run();self.assertEqual(r['nearMiss'],2);self.assertEqual([l['shortfallUnit'] for l in r['legs'][:2]],['PTS','REB']);self.assertTrue(all(l['normalizedShortfall'] is None for l in r['legs']))
 def test_dnp_prevents_complete_loss_even_when_another_leg_misses(self):
  self.f.grade(miss=(0,),dnp=(1,));r=self.f.run();self.assertEqual(r['outcome'],'ungradable');self.assertIsNone(r['nearMiss']);self.assertIsNone(r['legs'][1]['hit']);self.assertIsNone(r['legs'][1]['actual'])
 def test_missing_final_stat_is_not_a_miss(self):
  self.f.grade(missing=(1,));r=self.f.run();self.assertFalse(r['allLegsGradable']);self.assertIsNone(r['legs'][1]['hit']);self.assertIsNone(r['legs'][1]['shortfall'])
 def test_pending_ticket_generates_no_empty_daily_report(self):
  self.assertIsNone(self.f.run());self.assertEqual(list(self.f.engine.reports.glob('daily-*.json')),[])
 def test_overview_estimate_comparison_uses_identical_leg_cohort(self):
  from postgame_diagnostics import aggregate
  self.f.grade(miss=(0,));r=self.f.run();r['legs'][0]['probability']=None;s=aggregate([r]);self.assertEqual(s['probabilityLegs'],2);self.assertEqual(s['matchedProbabilityHitRate'],1);self.assertAlmostEqual(s['legHitRate'],2/3)
 def test_missing_pregame_estimates_are_explicit_and_not_backfilled(self):
  self.f.grade()
  with sqlite3.connect(self.f.forecasts.path) as db:db.execute('DELETE FROM forecasts')
  r=self.f.run();self.assertTrue(all(l['probability'] is None for l in r['legs']));self.assertIsNone(r['independenceFromArchivedMarginals'])
 def test_archived_snapshot_cache_invalidates_on_appended_contract(self):
  l=self.f.legs[0];sources=self.f.engine.sources;first=sources.inventory(l['gameId'],l['book']);sources.reset();self.assertEqual(sources.inventory(l['gameId'],l['book']),first)
  extra=deepcopy(l);extra['threshold']=10;self.f.forecasts.record([extra],NOW);sources.reset();after=sources.inventory(l['gameId'],l['book']);self.assertEqual(len(after),len(first)+1);self.assertTrue(any(x['leg']['threshold']==10 for x in after));self.assertTrue(all(x in after for x in first))
 def test_no_minutes_forecast_is_reconstructed(self):
  self.f.grade(miss=(0,));r=self.f.run();self.assertEqual(r['legs'][0]['minutes']['pregame']['reason'],'Pregame minutes projection unavailable.');self.assertEqual(r['legs'][0]['minutes']['actual'],30);self.assertIsNone(r['legs'][0]['minutes']['errorActualMinusProjected'])
 def test_verified_pretip_minutes_forecast_and_error_are_used(self):
  self.f.exact_minutes();boxes=self.f.grade(miss=(0,));boxes[self.f.legs[0]['gameId']]['players']['100']['statistics']['minutes']='12:30';boxes[self.f.legs[0]['gameId']]['fetchedAt']=(NOW+timedelta(days=2)).isoformat();self.f.pilot.save_game(next(iter(boxes.values())));r=self.f.run();m=r['legs'][0]['minutes'];self.assertTrue(m['pregame']['available']);self.assertEqual(m['pregame']['forecastId'],'exact-fixture');self.assertEqual(m['errorActualMinusProjected'],-19.5);self.assertEqual(r['legs'][0]['diagnosis']['classification'],'Potential contextual miss')
 def test_late_minutes_commit_is_rejected(self):
  self.f.exact_minutes(committed=NOW+timedelta(days=1));self.f.grade();r=self.f.run();self.assertFalse(r['legs'][0]['minutes']['pregame']['available'])
 def test_role_change_metadata_comes_only_from_pregame_archive(self):
  with sqlite3.connect(self.f.forecasts.path) as db:
   for id,p in db.execute('SELECT id,snapshot_json FROM forecasts').fetchall():
    v=json.loads(p);v['recommendation'].update(roleChanged=True,flags=['Team changed since last season; prior reduced']);db.execute('UPDATE forecasts SET snapshot_json=? WHERE id=?',(json.dumps(v),id))
  self.f.grade();r=self.f.run();self.assertTrue(r['legs'][0]['roleChanged']);self.assertTrue(r['legs'][0]['teamChanged']);self.assertIn('Pregame team-change indicator',r['legs'][0]['contextFlags'])
 def test_manual_research_quote_matches_exact_contracts_only(self):
  quote=self.f.pilot.quote({'legs':self.f.legs,'book':'fanduel','american':775,'stake':25,'boost':30},NOW)
  q=self.f.engine.sources.quote({},self.f.legs,'pilot');self.assertEqual(q['quoteId'],quote['quoteId']);self.assertEqual(q['american'],775);self.assertFalse(q['placementVerified']);self.assertAlmostEqual(q['entryPotentialReturn'],276.875)
  wrong=deepcopy(self.f.legs);wrong[0]['threshold']=10;self.assertIsNone(self.f.engine.sources.quote({},wrong,'pilot'))
 def test_new_archived_quote_revises_diagnostic_without_confirming_return(self):
  with self.f.bets.connect() as db:
   p=json.loads(db.execute('SELECT payload FROM bets').fetchone()[0]);p.update(quotedAmerican=None,priceSource='individual-product',potentialReturn=None);db.execute('UPDATE bets SET payload=?',(json.dumps(p),))
  self.f.grade(miss=(0,));r1=self.f.run();self.assertIsNone(r1['quote'])
  self.f.pilot.quote({'legs':self.f.legs,'book':'fanduel','american':775,'stake':25,'boost':30},NOW);r2=self.f.run();self.assertEqual(r2['revision'],r1['revision']+1);self.assertEqual(r2['quote']['american'],775);self.assertIsNone(r2['confirmedPayout']);self.assertIsNone(r2['confirmedProfit'])
 def test_manual_bookmaker_return_is_separate_from_NBA_outcome(self):
  self.f.grade(miss=(0,));self.f.bets.settle_manually(self.f.ticket['id'],{'status':'won','returned':123});r=self.f.run();self.assertEqual(r['outcome'],'lost');self.assertEqual(r['storedSettlementStatus'],'won');self.assertEqual(r['confirmedPayout'],123);self.assertEqual(r['confirmedProfit'],98)
 def test_cashout_and_refund_use_shared_actual_cash_evidence(self):
  self.f.grade(miss=(0,))
  for status,returned,profit in [('cashout',17,-8),('refunded',10,-15)]:
   self.f.bets.settle_manually(self.f.ticket['id'],{'status':status,'returned':returned,'confirmed':True})
   r=self.f.run();self.assertEqual(r['outcome'],'lost');self.assertEqual(r['storedSettlementStatus'],status);self.assertEqual(r['confirmedPayout'],returned);self.assertEqual(r['confirmedProfit'],profit)
 def test_correction_adds_revision_without_changing_prior_diagnosis(self):
  boxes=self.f.grade();r1=self.f.run();old=(self.f.engine.output/'revisions'/(r1['id']+'-r1.json')).read_bytes();box=next(iter(boxes.values()));box['players']['100']['statistics']['points']=0;box['fetchedAt']=(NOW+timedelta(days=2)).isoformat();self.f.pilot.save_game(box);r2=self.f.run();self.assertEqual(r2['revision'],2);self.assertEqual(r2['outcome'],'lost');self.assertEqual((self.f.engine.output/'revisions'/(r1['id']+'-r1.json')).read_bytes(),old)
 def test_only_minutes_correction_is_detected_and_timestamp_refresh_is_not(self):
  boxes=self.f.grade();r=self.f.run();box=next(iter(boxes.values()));box['fetchedAt']=(NOW+timedelta(days=1,hours=1)).isoformat();self.f.pilot.save_game(box);self.assertEqual(self.f.run()['revision'],r['revision']);box['players']['100']['statistics']['minutes']='31:00';box['fetchedAt']=(NOW+timedelta(days=2)).isoformat();self.f.pilot.save_game(box);self.assertEqual(self.f.run()['revision'],r['revision']+1)
 def test_repeated_processing_is_idempotent_and_reports_are_immutable(self):
  self.f.grade();r=self.f.run();files={p.name:p.read_bytes() for p in self.f.engine.reports.glob('*.json')};self.f.engine.tick();self.assertEqual(self.f.record()['revision'],r['revision']);self.assertEqual({p.name:p.read_bytes() for p in self.f.engine.reports.glob('*.json')},files)
 def test_diag_engine_never_changes_source_payloads_or_settlements(self):
  self.f.grade();paths=[self.f.bets.path,self.f.pilot.path,self.f.exact.path,self.f.forecasts.path];before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths};self.f.run();after={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths};self.assertEqual(before,after)
 def test_counterfactual_choice_is_pregame_only_and_labeled_hindsight(self):
  l=deepcopy(self.f.legs[0]);l['threshold']=10;l['recommendation']['estimatedHit']=95;self.f.forecasts.record([l],NOW+timedelta(minutes=1));self.f.grade(miss=(0,));r=self.f.run();c=r['counterfactuals'][0];self.assertEqual(c['status'],'hindsight-only');self.assertEqual(c['alternative']['threshold'],10);self.assertTrue(c['wouldTicketWin']);self.assertIsNone(c['payout']);self.assertIsNone(c['actualSGPQuote']);self.assertIn('outcome-blind',c['selectionPolicy'])
 def test_missing_alternative_prices_are_not_invented(self):
  l=deepcopy(self.f.legs[0]);l['threshold']=10;self.f.forecasts.record([l],NOW)
  with sqlite3.connect(self.f.forecasts.path) as db:
   for id,p in db.execute('SELECT id,snapshot_json FROM forecasts WHERE threshold=10').fetchall():
    v=json.loads(p);v['decimal']=None;v['american']=None;db.execute('UPDATE forecasts SET snapshot_json=? WHERE id=?',(json.dumps(v),id))
  self.f.grade(miss=(0,));r=self.f.run();self.assertEqual(r['counterfactuals'][0]['status'],'unavailable')
 def test_future_alternative_is_rejected_even_with_perfect_final_result(self):
  l=deepcopy(self.f.legs[0]);l['threshold']=10;self.f.forecasts.record([l],NOW)
  with sqlite3.connect(self.f.forecasts.path) as db:db.execute('UPDATE forecasts SET recorded_at=? WHERE threshold=10',((NOW+timedelta(days=1)).isoformat(),))
  self.f.grade(miss=(0,));r=self.f.run();self.assertEqual(r['counterfactuals'][0]['status'],'unavailable')
 def test_portfolio_repeats_count_distinct_tickets_not_leg_rows(self):
  self.f.grade(miss=(0,));r=self.f.run();b=deepcopy(r);b['id']='another';data=exposure([r,b]);self.assertEqual(data[0]['players'][0]['tickets'],2);self.assertEqual(data[0]['milestones'][0]['tickets'],2);self.assertEqual(data[0]['players'][0]['missAffectedTickets'],2);self.assertIn('not a portfolio loss probability',data[0]['riskConcentrationNote'])
 def test_research_and_wager_exposure_are_not_combined(self):
  self.f.grade();r=self.f.run();b=deepcopy(r);b.update(id='research',kind='pilot',researchOnly=True,stake=None);self.assertEqual(len(exposure([r,b])),2)
 def test_repeated_forecasts_and_nested_targets_do_not_inflate_calibration(self):
  self.f.grade();r=self.f.run();b=deepcopy(r);b['id']='another';b['legs'][0]['threshold']=10;b['legs'][0]['probability']=.99;c=calibration([r,b]);self.assertEqual(c['representatives'],3);self.assertEqual(c['distinctContracts'],4);self.assertEqual(c['scoredTicketLegReferences'],6)
 def test_date_and_model_context_scores_are_explicit(self):
  self.f.grade();r=self.f.run();c=calibration([r]);self.assertEqual(c['cohorts'][0]['overall']['n'],3);self.assertEqual(c['cohorts'][0]['overall']['blocks'],1);self.assertIsNone(c['cohorts'][0]['overall']['calibrationInterval']['lower']);self.assertFalse(c['cohorts'][0]['overall']['potentialCalibrationIssue'])
 def test_nba_game_context_uses_only_retained_final_schedule(self):
  self.f.grade();folder=self.f.root/'.cache/nba';folder.mkdir(parents=True);gid=self.f.legs[0]['gameId'];(folder/'schedule_2026-10-22.json').write_text(json.dumps({'games':[{'id':gid,'status':3,'away':{'abbreviation':'DEN','score':90},'home':{'abbreviation':'OKC','score':120}}]}));r=self.f.run();self.assertEqual(r['games'][0]['margin'],30);self.assertIsNone(r['games'][0]['pace']);self.assertIsNone(r['games'][0]['teamShooting'])

 def test_unknown_teams_are_not_invented_shared_exposure(self):
  self.f.grade();r=self.f.run();b=deepcopy(r);b['id']='another'
  for t in [r,b]:
   for l in t['legs']:l['team']=None
  self.assertEqual(exposure([r,b])[0]['teams'],[])
 def test_malformed_source_is_quarantined_without_mutating_it(self):
  self.f.grade()
  with self.f.bets.connect() as db:
   raw=json.loads(db.execute('SELECT payload FROM bets').fetchone()[0]);raw['legs'][0]['startsAt']='invalid';payload=json.dumps(raw);db.execute('UPDATE bets SET payload=?',(payload,))
  result=self.f.engine.tick();self.assertEqual(result['sourceFailures'],1);self.assertEqual(result['status'],'needs-review')
  with self.f.bets.connect() as db:self.assertEqual(db.execute('SELECT payload FROM bets').fetchone()[0],payload)

class ScoringAndGuardTests(unittest.TestCase):
 def rows(self,shared=False):
  out=[]
  for i in range(60):
   start=NOW+timedelta(days=14*(i//10));out.append({'id':str(i),'p':.9,'y':0,'legs':[{'playerId':'shared' if shared else str(i),'gameId':str(i),'startsAt':start.isoformat()}]})
  return out
 def test_scores_and_grouped_evidence_gate(self):
  from shadow_pilot_evaluation import overlap_blocks
  rows=self.rows();s=stats(rows,overlap_blocks(rows));self.assertAlmostEqual(s['brier'],.81);self.assertAlmostEqual(s['logLoss'],-__import__('math').log(.1));self.assertTrue(s['potentialCalibrationIssue']);rows=self.rows(shared=True);s=stats(rows,overlap_blocks(rows));self.assertEqual(s['blocks'],1);self.assertFalse(s['potentialCalibrationIssue']);self.assertIsNone(s['calibrationInterval']['lower'])
 def test_correct_probability_range_membership(self):
  from postgame_diagnostics import BINS
  for value,expected in [(.7,.7),(.8,.8),(.9,.9),(.95,.95),(.999,.95)]:self.assertEqual(next(lo for lo,hi in BINS if lo<=value<hi),expected)
 def test_minutes_parsing_uses_no_injury_inference(self):
  self.assertAlmostEqual(minutes('PT31M30.00S'),31.5);self.assertEqual(minutes('12:30'),12.5);self.assertIsNone(minutes('DNP'));self.assertIsNone(minutes(float('nan')))
 def test_idle_scheduler_gate(self):
  with TemporaryDirectory() as folder:
   status={'status':'running','error':None,'activeJob':None,'leaseOwned':True,'nextWindow':(NOW+timedelta(minutes=20)).isoformat()};self.assertTrue(idle_guard(folder,NOW,lambda:status)['allowed']);self.assertFalse(idle_guard(folder,NOW,lambda:{**status,'activeJob':'busy'})['allowed']);self.assertFalse(idle_guard(folder,NOW,lambda:{**status,'nextWindow':(NOW+timedelta(minutes=2)).isoformat()})['allowed']);self.assertFalse(idle_guard(folder,NOW,lambda:{**status,'leaseOwned':False})['allowed'])
 def test_all_frozen_computations_and_existing_settlement_sources_are_unchanged(self):
  root=Path(__file__).resolve().parents[1];before=json.loads((root/'reports/postgame-diagnostics/before/manifest.json').read_text())
  for rel in ['recommendations.py','betlog.py','shadow_settlement.py','shadow_forecasts.py','exact_shadow.py','research_scheduler.py','web/exact-optimizer.mjs','web/points-math.mjs','web/sgp-compatibility.mjs','minutes_challenger.py']:
   from full_stack_performance_audit_guard import before_full_stack_performance
   raw=before_full_stack_performance(rel,(root/rel).read_bytes())
   if rel=='betlog.py':
    from stability_audit_guard import before_stability
    raw=before_stability(rel,raw)
    self.assertEqual(hashlib.sha256(raw).hexdigest(),json.loads((root/'docs/betlog-financial-source-hashes.json').read_text())['sourceHashes'][rel]);continue
   if rel=='research_scheduler.py':
    from feed_recovery_audit_guard import before_feed_recovery
    raw=before_feed_recovery(rel,raw)
    hook="                # Supplemental refresh is nonblocking and never changes the frozen collection pool.\n                if getattr(self,'pregame_refresh',None):\n                    try:self.pregame_refresh(schedule)\n                    except Exception:pass\n"
    self.assertEqual(raw.decode().count(hook),1);raw=raw.decode().replace(hook,'').encode()
   self.assertEqual(hashlib.sha256(raw).hexdigest(),before[rel],rel)
  # New HTTP routes are additive. Strip only the exact, reviewed adapter hook;
  # all prior server wiring must still match the original historical hash.
  server=before_playground('server.py',(root/'server.py').read_text())
  explorer=json.loads((root/'docs/player-explorer-source-hashes.json').read_text())
  self.assertEqual(hashlib.sha256(server.encode()).hexdigest(),explorer['sourceHashes']['server.py'])
  self.assertEqual(server.count(explorer['serverHook']),1);server=server.replace(explorer['serverHook'],'')
  self.assertEqual(hashlib.sha256(server.encode()).hexdigest(),explorer['priorHashes']['server.py'])
  tracker=json.loads((root/'docs/live-sgp-tracker-source-hashes.json').read_text())
  self.assertEqual(hashlib.sha256(server.encode()).hexdigest(),tracker['sourceHashes']['server.py'])
  for patch in tracker['serverReversals']:
   self.assertEqual(server.count(patch['addedText']),1);server=server.replace(patch['addedText'],patch['priorText'],1)
  self.assertEqual(hashlib.sha256(server.encode()).hexdigest(),tracker['priorHashes']['server.py'])
  game_lab=json.loads((root/'docs/game-lab-source-hashes.json').read_text())
  self.assertEqual(hashlib.sha256(server.encode()).hexdigest(),game_lab['sourceHashes']['server.py'])
  self.assertEqual(server.count(game_lab['serverHook']),1);server=server.replace(game_lab['serverHook'],'')
  self.assertEqual(hashlib.sha256(server.encode()).hexdigest(),game_lab['priorHashes']['server.py'])
  adaptive=json.loads((root/'docs/adaptive-pricing-source-hashes.json').read_text())
  self.assertEqual(hashlib.sha256(server.encode()).hexdigest(),adaptive['sourceHashes']['server.py'])
  self.assertEqual(server.count(adaptive['serverHook']),1);server=server.replace(adaptive['serverHook'],'')
  self.assertEqual(hashlib.sha256(server.encode()).hexdigest(),adaptive['priorServerSha256'])
  quality=json.loads((root/'docs/data-quality-source-hashes.json').read_text())
  self.assertEqual(hashlib.sha256(server.encode()).hexdigest(),quality['sourceHashes']['server.py'])
  for patch in quality['serverReversals']:
   self.assertEqual(server.count(patch['addedText']),1);server=server.replace(patch['addedText'],patch['priorText'],1)
  self.assertEqual(hashlib.sha256(server.encode()).hexdigest(),quality['priorServerSha256'])
  role_import='from role_detection import auxiliary as role_auxiliary\n'
  role_field=", 'roleAuxiliary':role_auxiliary(data['PlayerGameLog'])"
  self.assertEqual(server.count(role_import),1);self.assertEqual(server.count(role_field),1)
  server=server.replace(role_import,'').replace(role_field,'')
  extra="from pregame_http import attach_pregame\nHandler=attach_pregame(Handler,ROOT,PARLAY,RESEARCH,fetch_game_roster,read_shadow_log)\n"
  self.assertEqual(server.count(extra),1);server=server.replace(extra,'')
  route="        if url.path == '/api/version':\n            return AppAssetHandler.do_GET(self)\n"
  self.assertEqual(server.count(route),1);server=server.replace(route,'')
  hook="# Additive advisor adapter; existing handlers and model/scheduler wiring are unchanged.\nfrom advisor_http import attach_advisor\nHandler.settlement_checkers=[BET_CHECKER,*([SHADOW.settler] if SHADOW else []),*([EXACT_SHADOW.settler] if EXACT_SHADOW else [])]\nHandler=attach_advisor(Handler,PARLAY,ROOT,RESEARCH)\nfrom insights_http import attach_insights\nHandler=attach_insights(Handler,ROOT,MODEL_HEALTH,RESEARCH)\n\n"
  self.assertEqual(server.count(hook),1)
  self.assertEqual(hashlib.sha256(server.replace(hook,'').encode()).hexdigest(),before['server.py'])
