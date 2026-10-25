"""Synthetic role/rotation fixtures. No provider, probability or wager writes."""
import copy
from datetime import date,datetime,timedelta,timezone
import hashlib,json,tempfile,unittest
from pathlib import Path
from role_detection import detect,rank_test,holm,clean,change_point,cusum,auxiliary,monitored_games,POLICY,POLICY_SHA
from role_research import future_label
from pregame_intelligence import PregameService


DAY='2026-02-20';NOW=datetime(2026,2,20,19,tzinfo=timezone.utc)
GAME={'id':'0022600001','status':1,'startsAt':'2026-02-20T23:00:00Z','away':{'id':'1','abbreviation':'BOS'},'home':{'id':'2','abbreviation':'NYK'}}
ROW={'playerId':'100','name':'Player','team':'BOS','teamId':'1','gameId':GAME['id'],'gameStatus':1,'startsAt':GAME['startsAt'],'recommendation':{'estimatedHit':85,'eligible':True}}
def games(minutes,team='BOS'):
 return [{'id':str(i),'date':(date.fromisoformat(DAY)-timedelta(days=i+1)).isoformat(),'team':team,'MIN':float(v),'FGA':14.,'FG3A':5.} for i,v in enumerate(minutes)]


class RotationTests(unittest.TestCase):
 def test_stable_and_one_unusual_game(self):
  self.assertEqual(detect(games([30]*40),[],DAY,'BOS')['state'],'stable')
  for value in (4,55,79):self.assertEqual(detect(games([value]+[30]*39),[],DAY,'BOS')['state'],'stable')
 def test_possible_then_sustained_requires_separate_halves(self):
  a=detect(games([40]*5+[30]*35),[],DAY,'BOS');self.assertEqual(a['state'],'possible')
  b=detect(games([40]*10+[30]*30),[],DAY,'BOS');self.assertEqual(b['state'],'sustained')
  self.assertTrue(all(x['persistence'] and x['window']==10 for x in b['signals']))
 def test_downward_shift(self):
  d=detect(games([20]*10+[35]*30),[],DAY,'BOS');self.assertEqual(d['state'],'sustained');self.assertTrue(any(s['difference']<0 for s in d['signals']))
 def test_shooting_usage_changes_without_minutes_change(self):
  gs=games([30]*40)
  for g in gs[:10]:g.update(FGA=24.,FG3A=10.)
  d=detect(gs,[],DAY,'BOS');self.assertEqual(d['state'],'sustained');self.assertNotIn('MIN',{s['channel'] for s in d['signals']})
 def test_no_linear_minutes_probability_assumption(self):
  d=detect(games([40]*10+[30]*30),[],DAY,'BOS');self.assertFalse(d['probabilitiesAdjusted']);self.assertFalse(d['eligibilityAdjusted'])
  self.assertNotIn('probability',d);self.assertIn('conditional-on-appearance',d['interpretation'])
 def test_small_domain_change_not_large_effect(self):
  gs=games([31]*10+[30]*30);self.assertEqual(detect(gs,[],DAY,'BOS')['state'],'stable')
 def test_fewer_than_five_current_appearances_insufficient(self):
  gs=games([40]*4+[30]*36);self.assertEqual(detect(gs[:4],gs[4:],DAY,'BOS')['state'],'insufficient')
 def test_missing_identity_and_unknown_team_not_stable(self):
  self.assertEqual(detect(games([30]*40),[],DAY,'BOS',identity_verified=False)['state'],'insufficient')
  self.assertEqual(detect(games([30]*40),[],DAY,'NYK')['state'],'insufficient')
 def test_team_change_does_not_relabel_old_rotation_as_current(self):
  d=detect(games([30]*40),[],DAY,'NYK');self.assertTrue(d['teamChangedRecently']);self.assertEqual(d['sameTeamAppearances'],0)
 def test_insufficient_is_not_stable(self):
  for n in (0,4,10,24):self.assertEqual(detect(games([30]*n),[],DAY,'BOS')['state'],'insufficient')
 def test_today_and_future_target_stats_do_not_enter_detector(self):
  base=games([30]*40);expected=detect(base,[],DAY,'BOS')
  for v in (1,80):
   d=detect([{'id':'target','date':DAY,'MIN':v,'FGA':70,'FG3A':70,'team':'BOS'}]+base,[],DAY,'BOS')
   self.assertEqual(d['state'],expected['state']);self.assertEqual(d['minutes'],expected['minutes']);self.assertEqual(d['channels'],expected['channels']);self.assertEqual(d['quality']['futureExcluded'],1)
 def test_duplicates_not_extra_evidence_and_conflicts_suppress_classification(self):
  gs=games([30]*40);a=detect(gs+gs[:1],[],DAY,'BOS');self.assertEqual(a['sameTeamAppearances'],40)
  b=copy.deepcopy(gs[0]);b['FGA']=99;self.assertEqual(detect([b]+gs,[],DAY,'BOS')['state'],'insufficient')
 def test_invalid_minutes_and_bool_rejected(self):
  invalid=[None,float('nan'),float('inf'),True,-1,0,100]
  for value in invalid:
   gs=games([30]*40);gs[0]['MIN']=value;a=detect(gs,[],DAY,'BOS');self.assertEqual(a['quality']['invalidExcluded'],1)
 def test_missing_attempts_are_not_zero_or_filled(self):
  gs=[{k:v for k,v in g.items() if k not in ('FGA','FG3A')} for g in games([30]*40)]
  d=detect(gs,[],DAY,'BOS');self.assertEqual(d['coverage']['FGA'],0);self.assertEqual(d['channels']['FG3A36']['windows'],[])
  self.assertEqual(d['state'],'stable');self.assertEqual(d['coverage']['potentialAssists'],'Unavailable')
 def test_rate_exposure_floor(self):
  gs=games([3]*40);d=detect(gs,[],DAY,'BOS');self.assertEqual(d['coverage']['FGA'],0)
 def test_late_history_gap_suppresses_fresh_claim(self):
  gs=games([30]*40)
  for g in gs:g['date']=(date.fromisoformat(g['date'])-timedelta(days=60)).isoformat()
  self.assertEqual(detect(gs,[],DAY,'BOS')['state'],'insufficient')
 def test_rank_test_ties_and_direction(self):
  a=rank_test([30]*10,[30]*20);self.assertEqual(a['p'],1);self.assertEqual(a['cliff'],0)
  b=rank_test([40]*10,[30]*20);self.assertEqual(b['cliff'],1);self.assertLess(b['p'],.001)
 def test_fixed_family_includes_missing_channels(self):
  a=holm([{'p':.001}]);self.assertEqual(a[0]['adjustedP'],.006)
  b=holm([{'p':.01},{'p':.005}]);self.assertTrue(all(x['adjustedP']>=x['p'] for x in b))
 def test_repeated_look_budget_and_policy_hash(self):
  self.assertEqual(POLICY['sustainedAdjustedP'],.05/82)
  self.assertEqual(POLICY_SHA,hashlib.sha256(json.dumps(POLICY,sort_keys=True,separators=(',',':')).encode()).hexdigest())
 def test_cusum_and_change_point_are_descriptive_diagnostics(self):
  gs=games([40]*10+[30]*30);values=[g['MIN'] for g in reversed(gs)];dates=[g['date'] for g in reversed(gs)]
  cp=change_point(values,dates);self.assertTrue(cp['supported']);self.assertEqual(cp['afterN'],10)
  self.assertTrue(cusum([40]*10,[30]*20,3)['changed']);self.assertFalse(cusum([30]*10,[30]*20,3)['changed'])
 def test_auxiliary_does_not_mutate_frozen_shadow_input(self):
  rows=[{'GAME_ID':'1','FGA':12,'FG3A':4,'FTA':3,'TOV':2},{'GAME_ID':'2','FGA':None}];before=copy.deepcopy(rows)
  from shadow_models import auxiliary as frozen
  old=frozen(rows);new=auxiliary(rows);self.assertEqual(rows,before);self.assertEqual(old['1'],{'FGA':12,'FTA':3,'TOV':2});self.assertEqual(new['1'],{'FGA':12.,'FG3A':4.});self.assertNotIn('2',new)
 def test_only_exact_matching_saved_auxiliary_fields(self):
  gs=games([30]);data={'games':gs,'auxiliary':{'wrong':{'FGA':99},'0':{'FGA':14,'TOV':7}},'roleAuxiliary':{'0':{'FG3A':5}}}
  before=copy.deepcopy(data);merged=monitored_games(data);self.assertEqual(merged[0]['FGA'],14);self.assertEqual(merged[0]['FG3A'],5);self.assertNotIn('TOV',merged[0]);self.assertEqual(data,before)
 def test_future_label_is_separate_not_an_input(self):
  p=games([30]*40);a=detect(p,[],DAY,'BOS');label=future_label(p,games([40]*20));self.assertTrue(label['minutesShift']);self.assertEqual(a,detect(p,[],DAY,'BOS'))
  self.assertTrue(future_label(p,games([30]*20))['stableProxy'])
 def test_optional_attempt_cache_leaves_bayesian_output_bit_identical(self):
  from recommendations import assess_leg,model_context
  row={**ROW,'metric':'PTS','threshold':20,'decimal':1.5,'breakEven':100/1.5,'checkedAt':NOW.isoformat()}
  for minutes in (30,40):
   cur=games([minutes]*10);prior=games([30]*30)
   for g in cur+prior:g.update(PTS=25,REB=8,AST=6,FG3M=2)
   for i,g in enumerate(prior):g.update(id='prior'+str(i),date=(date(2025,4,15)-timedelta(days=i)).isoformat())
   a={'games':cur};b={'games':prior};ctx=model_context(DAY,GAME)
   old=assess_leg(row,ctx,a,b,now=NOW)
   enriched={**a,'roleAuxiliary':{g['id']:{'FGA':g['FGA'],'FG3A':g['FG3A']} for g in cur}}
   self.assertEqual(old,assess_leg(row,ctx,enriched,b,now=NOW))
   self.assertEqual(old['priorGames'],5 if minutes==40 else 20)


class PregameRotationTests(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
 def tearDown(self):self.tmp.cleanup()
 def service(self,stale=False):
  def logs(pid,season,kind):return {'player':{'id':pid},'season':season,'fetchedAt':NOW.isoformat(),'stale':stale,'games':games([40]*10+[30]*30) if season=='2025-26' else []}
  s=PregameService(self.root,None,logs,clock=lambda:NOW)
  s.snapshot={'snapshotId':'one','retrievedAt':NOW.isoformat(),'sources':[],'rosters':{GAME['id']:{'teams':[{'team':GAME['away'],'players':[{'id':'100','name':'Player'}],'fetchedAt':NOW.isoformat()}]}}};s.games={GAME['id']:GAME};return s
 def test_descriptive_flags_never_edit_probability_or_eligibility(self):
  s=self.service();row=s.annotate(ROW,GAME);self.assertEqual(row['recommendation'],ROW['recommendation']);self.assertNotIn('pregame',ROW)
  self.assertEqual(row['pregame']['rotation']['state'],'sustained');self.assertFalse(row['pregame']['rotation']['probabilitiesAdjusted'])
 def test_stale_history_is_insufficient(self):
  s=self.service(True);self.assertEqual(s.annotate(ROW,GAME)['pregame']['rotation']['state'],'insufficient')
 def test_missing_or_future_retrieval_does_not_claim_supported_role(self):
  s=self.service();s.logs=lambda *a:{'games':games([40]*10+[30]*30),'fetchedAt':'2026-02-21T20:00:00Z'}
  self.assertEqual(s.annotate(ROW,GAME)['pregame']['rotation']['state'],'insufficient')
 def test_missing_or_wrong_cached_player_id_cannot_establish_a_role(self):
  for player in (None,{}, {'id':None},{'id':'999'}):
   s=self.service();s.logs=lambda *a:{'player':player,'games':games([40]*10+[30]*30),'fetchedAt':NOW.isoformat()}
   r=s.annotate(ROW,GAME)['pregame']['rotation'];self.assertFalse(r['historyIdentityVerified']);self.assertEqual(r['state'],'insufficient')
 def test_posttip_is_not_new_pregame_observation(self):
  s=self.service();s.clock=lambda:NOW+timedelta(hours=5);d=s.annotate(ROW,{**GAME,'status':2})['pregame']['rotation'];self.assertFalse(d['pregameCurrent']);self.assertEqual(d['state'],'insufficient')
 def test_automated_refresh_journal_is_immutable_and_idempotent(self):
  s=self.service();a=s.record_rotations([GAME]);b=s.record_rotations([GAME]);folder=self.root/'data/pregame-intelligence/rotations'
  self.assertEqual(a,b);self.assertEqual(len(list(folder.glob('*.json'))),2)
  receipt=json.loads(next(folder.glob('*.receipt.json')).read_text());self.assertTrue(receipt['eligible']);self.assertLess(receipt['committedAt'],GAME['startsAt'])
 def test_after_tip_and_missing_receipts_are_not_backfilled(self):
  s=self.service();s.record_rotations([GAME]);folder=self.root/'data/pregame-intelligence/rotations';p=next(folder.glob('*.receipt.json'));p.unlink()
  s.record_rotations([GAME]);self.assertEqual(len(list(folder.glob('*.receipt.json'))),0)
  s.clock=lambda:NOW+timedelta(hours=5);self.assertEqual(s.record_rotations([GAME]),[])
 def test_verified_lineup_and_availability_stay_separate(self):
  s=self.service();p=s.annotate(ROW,GAME)['pregame'];r=p['rotation'];self.assertEqual(r['verifiedContext']['availability'],'Unknown');self.assertFalse(r['verifiedContext']['lineupConfirmed']);self.assertIn('Statistical evidence',r['warnings'][0])


if __name__=='__main__':unittest.main()
