import unittest,tempfile,json,sqlite3,hashlib,subprocess
from pathlib import Path
from replay_core import *
from replay_audit import readonly,code_graph
from replay_research import quote_reference,sandbox
CUT='2025-01-03T18:00:00+00:00';TIP='2025-01-04T00:00:00+00:00'
def leg(**kw):return {'id':'leg','gameId':'0022400100','book':'fanduel','playerId':'101','name':'Sample','metric':'PTS','threshold':15,'american':-150,'decimal':1+100/150,'startsAt':TIP,'checkedAt':CUT,'updatedAt':CUT,'gameStatus':1,'recommendation':{'asOfDate':'2025-01-03','estimatedHit':80,'eligible':True,'status':'ready'},**kw}
def case(**kw):return {'id':'case','book':'fanduel','gameId':'0022400100','slate':'2025-01-03','informationCutoff':CUT,'rows':[leg()],**kw}
def record(**kw):return {'caseId':'case','policyId':'a','book':'fanduel','gameId':'0022400100','slate':'2025-01-03','informationCutoff':CUT,'selected':[leg()],'estimatedProbability':.8,'stake':25,'boost':0,**kw}
class ReplayGates(unittest.TestCase):
 def test_exact_row_and_historical_clock(self):self.assertEqual(validate_row(leg(),CUT,'2025-01-03','fanduel','0022400100'),[]);self.assertTrue(validate_case(case()))
 def test_later_prices_are_never_substituted(self):self.assertIn('price_from_future',validate_row(leg(checkedAt='2025-01-03T18:00:01Z'),CUT,'2025-01-03','fanduel','0022400100'))
 def test_later_provider_timestamp_is_excluded(self):self.assertIn('provider_timestamp_future',validate_row(leg(updatedAt='2025-01-03T19:00:00Z'),CUT,'2025-01-03','fanduel','0022400100'))
 def test_stale_and_unknown_price_cutoffs(self):
  for l,reason in [(leg(checkedAt='2025-01-03T17:00:00Z'),'stale_price'),(leg(checkedAt=None,updatedAt=None),'price_or_tip_time_unknown')]:self.assertIn(reason,validate_row(l,CUT,'2025-01-03','fanduel','0022400100'))
 def test_final_or_inplay_rows_are_not_replayed(self):
  for status in (2,3):self.assertIn('not_pregame',validate_row(leg(gameStatus=status),CUT,'2025-01-03','fanduel','0022400100'))
 def test_same_game_and_book_are_exact(self):
  for l in [leg(gameId='0022400101'),leg(book='bet365'),leg(playerId=None)]:self.assertIn('identity_or_scope',validate_row(l,CUT,'2025-01-03','fanduel','0022400100'))
 def test_missing_prices_and_mismatched_decimal_are_unknown(self):
  for l in [leg(american=None),leg(decimal=3)]:self.assertIn('missing_or_inconsistent_price',validate_row(l,CUT,'2025-01-03','fanduel','0022400100'))
 def test_model_date_and_future_history_are_checked(self):
  l=leg(recommendation={'asOfDate':'2025-01-04','estimatedHit':80});self.assertIn('model_cutoff_mismatch',validate_row(l,CUT,'2025-01-03','fanduel','0022400100'))
  f={'valid':True,'earlier':[{'date':'2025-01-03'}],'provenance':[]};self.assertIn('future_history',validate_row(leg(),CUT,'2025-01-03','fanduel','0022400100',f))
 def test_history_must_have_been_fetched_by_cutoff(self):
  f={'valid':True,'earlier':[],'provenance':[{'fetchedAt':'2025-01-03T19:00:00Z'}]};self.assertIn('history_unavailable_at_cutoff',validate_row(leg(),CUT,'2025-01-03','fanduel','0022400100',f))
 def test_generation_cannot_receive_results_even_nested(self):
  for key in FORBIDDEN:
   with self.assertRaisesRegex(ValueError,'Postgame'):assert_generation_input({'rows':[{'nested':{key:1}}]})
 def test_duplicate_contracts_cannot_inflate_pool(self):
  with self.assertRaisesRegex(ValueError,'Duplicate'):validate_case(case(rows=[leg(),leg()]))
 def test_reproducibility_tiers_require_all_evidence(self):
  args={k:True for k in ['has_pool','has_prices','has_model','has_cutoff','code_complete','settings_complete','clock_exact','output_saved','pretip_commit','scope_exact']};self.assertEqual(decision_classification(**args),'fully-reproducible');self.assertEqual(decision_classification(**{**args,'clock_exact':False}),'partially-reproducible');self.assertEqual(decision_classification(**{**args,'has_pool':False}),'unreplayable')
 def test_recorded_module_graph_needs_transitive_hashes(self):
  a=b"import {x} from './dep.mjs';";b=b'export const x=1;';h=lambda s:hashlib.sha256(s).hexdigest();catalog={('web/parlay-optimizer.mjs',h(a)):a,('web/dep.mjs',h(b)):b};self.assertFalse(code_graph({'web/parlay-optimizer.mjs':h(a)},catalog)['complete']);self.assertTrue(code_graph({'web/parlay-optimizer.mjs':h(a),'web/dep.mjs':h(b)},catalog)['complete'])
 def test_settlement_tables_and_columns_are_inaccessible_to_inventory(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'a.sqlite3'
   with sqlite3.connect(path) as db:db.executescript("CREATE TABLE final_games(payload TEXT);CREATE TABLE forecasts(id TEXT,payload TEXT,state TEXT,settlement TEXT);INSERT INTO forecasts VALUES('x','{}','won','{}');")
   with readonly(path) as db:
    self.assertEqual(db.execute('SELECT payload FROM forecasts').fetchone()[0],'{}')
    for sql in ['SELECT payload FROM final_games','SELECT settlement FROM forecasts','SELECT state FROM forecasts']:
     with self.assertRaises(sqlite3.DatabaseError):db.execute(sql).fetchall()
 def test_labels_on_protected_season_are_not_even_accessed(self):
  class Forbidden(dict):
   def get(self,*a):raise AssertionError('Protected outcome accessed')
  r=record(slate='2026-10-24');self.assertEqual(grade_selection(r,Forbidden())['status'],'withheld-reserved-period')
 def test_old_season_label_cannot_bypass_actual_time_reservation(self):
  self.assertEqual(grade_selection(record(informationCutoff='2026-10-24T18:00:00Z'),{})['status'],'withheld-reserved-period');self.assertEqual(grade_selection(record(selected=[leg(startsAt='2026-10-25T00:00:00Z')]),{})['status'],'withheld-reserved-period')
 def test_complete_ticket_grading_uses_appearance_and_final_counts(self):
  label={contract(leg()):{'source':'NBA final box score','gameStatus':3,'played':True,'value':15}};self.assertEqual(grade_selection(record(),label)['completeTicketOutcome'],1);label[contract(leg())]['value']=14;self.assertEqual(grade_selection(record(),label)['completeTicketOutcome'],0)
 def test_dnp_missing_or_unverified_finals_never_become_losses(self):
  for l in [{'source':'ESPN live','gameStatus':2,'played':True,'value':1},{'source':'NBA final box score','gameStatus':3,'played':False,'value':0},{}]:self.assertIsNone(grade_selection(record(),{contract(leg()):l})['completeTicketOutcome'])
 def test_quotes_require_exact_contract_book_cutoff_and_terms(self):
  q={'id':'quote','book':'fanduel','contracts':[leg()],'observedAt':CUT,'stake':25,'boost':0};self.assertIsNotNone(quote_reference(record(),[q]));
  for extra in [{'book':'bet365'},{'observedAt':'2025-01-03T19:00:00Z'},{'contracts':[leg(threshold=20)]},{'boost':30}]:self.assertIsNone(quote_reference(record(),[{**q,**extra}]))
class EvaluationTests(unittest.TestCase):
 def test_brier_log_loss_and_calibration_known_fixture(self):
  r=[record(completeTicketOutcome=1),record(estimatedProbability=.2,completeTicketOutcome=0)];s=scores(r);self.assertAlmostEqual(s['brier'],.04);self.assertAlmostEqual(s['logLoss'],-math.log(.8));self.assertEqual(s['hitFrequency'],.5);self.assertEqual(sum(x['n'] for x in s['calibration']),2)
 def test_ungraded_tickets_are_not_zero_outcomes(self):self.assertEqual(scores([record(completeTicketOutcome=None)])['n'],0)
 def test_intervals_withheld_for_sparse_dates(self):self.assertIsNone(grouped_interval([record()]*10,[.1]*10)['lower'])
 def test_paired_date_intervals_keep_all_overlapping_rows_in_cluster(self):
  rows=[record(slate='2025-01-'+str(i+1).zfill(2)) for i in range(8) for _ in range(3)];s=grouped_interval(rows,[.1]*24);self.assertEqual(s['dateGroups'],8);self.assertAlmostEqual(s['lower'],.1);self.assertAlmostEqual(s['upper'],.1)
 def test_shared_players_connect_dates_for_strict_sensitivity(self):
  rows=[]
  for i in range(8):
   for p,prob in [('a',.8),('b',.7)]:rows.append(record(caseId=str(i),slate='2025-01-'+str(i+1).zfill(2),policyId=p,estimatedProbability=prob,completeTicketOutcome=1))
  r=paired_comparison(rows,'a','b');self.assertEqual(r['bothGradable'],8);self.assertEqual(r['strictConnectedOverlapGroups'],1);self.assertIsNone(r['strictInterval']['lower']);self.assertAlmostEqual(r['brierDifferenceChallengerMinusBaseline']['estimate'],.05)
  # Baseline players/games differ every date; the challenger's repeated player
  # must still connect all paired errors into one strict dependence group.
  for i,r in enumerate(rows):
   r['gameId']=str(224000100+i//2);r['selected']=[leg(playerId=str(100+i) if r['policyId']=='a' else '999')]
  self.assertEqual(paired_comparison(rows,'a','b')['strictConnectedOverlapGroups'],1)
 def test_failed_selection_preserves_paired_coverage_without_imputed_loss(self):
  r=paired_comparison([record(policyId='a'),record(policyId='b',selected=[])],'a','b');self.assertEqual(r['identicalSnapshots'],1);self.assertEqual(r['bothSelected'],0);self.assertEqual(r['bothGradable'],0)
 def test_duplicate_policy_cases_and_uncertainty_misalignment_rejected(self):
  with self.assertRaises(ValueError):paired_comparison([record(),record()],'a','b')
  with self.assertRaises(ValueError):grouped_interval([record()],[])
 def test_compatibility_shim_enabled_matches_real_solver_and_off_is_explicit(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d).resolve();sandbox(path,[])
   rows=[leg(id='three',metric='FG3M',threshold=5),leg(id='points',threshold=10),leg(id='other',playerId='102')]
   data=encode(rows)
   code="import {optimizeAutomatic as real} from './web/automatic-optimizer.mjs';import {optimizeAutomatic as clone} from './web/replay-auto.mjs';import {setCompatibility} from './web/replay-compatibility.mjs';const rows="+data+";const c={book:'fanduel',gameId:'0022400100',minLegs:3,maxLegs:3,now:Date.parse('2025-01-03T18:00:00Z'),maxRuntimeMs:1000};const a=real(rows,c),b=clone(rows,c);setCompatibility(false);const off=clone(rows,c);console.log(JSON.stringify([a.primary?.id||null,b.primary?.id||null,off.primary?.legCount]));"
   r=subprocess.run(['node','--permission','--allow-fs-read='+str(path),'--input-type=module','-e',code],cwd=path,text=True,capture_output=True,check=True);self.assertEqual(json.loads(r.stdout),[None,None,3])
 def test_node_permission_boundary_denies_labels_writes_and_network(self):
  with tempfile.TemporaryDirectory() as d,tempfile.TemporaryDirectory() as outside:
   allowed=str(Path(d).resolve());secret=Path(outside).resolve()/'labels.json';secret.write_text('{"outcome":1}')
   code="import fs from 'node:fs';let blocked=0;try{fs.readFileSync("+json.dumps(str(secret))+")}catch(e){if(e.code==='ERR_ACCESS_DENIED')blocked++;}try{fs.writeFileSync("+json.dumps(allowed+'/write.txt')+",'x')}catch(e){if(e.code==='ERR_ACCESS_DENIED')blocked++;}try{await fetch('http://127.0.0.1:8765')}catch(e){if((e.cause?.code||e.code)==='ERR_ACCESS_DENIED')blocked++;}console.log(blocked);"
   r=subprocess.run(['node','--permission','--allow-fs-read='+allowed,'--input-type=module','-e',code],text=True,capture_output=True,check=True);self.assertEqual(r.stdout.strip(),'3');self.assertFalse((Path(d)/'write.txt').exists())
if __name__=='__main__':unittest.main()
