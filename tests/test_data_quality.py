import ast, copy, hashlib, json, logging, sqlite3, tempfile, threading, time, unittest
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch
from data_quality import *
from quality_monitor import QualityMonitor, backup_checks, database_probe, runtime_checks

AT=datetime.now(timezone.utc);STAMP=AT.isoformat();TIP=(AT+timedelta(hours=2)).isoformat()
GAME={'id':'0022600100','startsAt':TIP,'status':1,'away':{'id':'1','abbreviation':'LAL'},'home':{'id':'2','abbreviation':'GSW'}}
def row(**kw):return dict(id='one',book='fanduel',gameId=GAME['id'],playerId='101',name='Player One',team='LAL',metric='PTS',threshold=20,american=-200,decimal=1.5,breakEven=100/1.5,checkedAt=STAMP,startsAt=TIP,gameStatus=1,recommendation={'status':'ready','eligible':True,'estimatedHit':80},**kw)
def board(rows=None,**kw):return dict(game=copy.deepcopy(GAME),book='fanduel',metric='PTS',status='ready',pricesAt=STAMP,rows=[row()] if rows is None else rows,coverage={'status':'unknown','providerCompletenessVerified':False},**kw)
def history():
 g={'id':'0022600099','date':(AT-timedelta(days=1)).date().isoformat(),'team':'LAL','opponent':'GSW','venue':'away','PTS':25,'REB':5,'AST':6,'FG3M':3,'MIN':32,'PRA':36,'PR':30,'PA':31,'RA':11}
 return {'games':[g]}
class InputTests(unittest.TestCase):
 def test_valid_inputs_preserve_probability_and_offer(self):
  a=row();b=validate_rows([a],GAME,'PTS','fanduel',AT.timestamp())[0];self.assertEqual(b['recommendation'],a['recommendation']);self.assertEqual(b['dataQuality']['status'],'healthy');self.assertEqual(a,row())
 def test_unknown_completeness_is_not_healthy(self):self.assertEqual(board_quality(board(),AT.timestamp())['dataQuality']['status'],'unknown');self.assertEqual(aggregate([]),'unknown');self.assertEqual(aggregate(['healthy','unknown']),'unknown')
 def test_verified_completeness_can_be_healthy(self):
  b=board();b['coverage']={'status':'complete','providerCompletenessVerified':True};self.assertEqual(board_quality(b,AT.timestamp())['dataQuality']['status'],'healthy')
 def test_missing_provider_and_partial_responses(self):
  for b,code in [(board([]),'market-missing'),(board(), 'provider-partial')]:
   if code=='provider-partial':b['coverage']['status']='partial'
   q=board_quality(b,AT.timestamp())['dataQuality'];self.assertEqual(q['status'],'incomplete');self.assertIn(code,[e['code'] for e in q['issues']])
 def test_count_change_is_suspicious_not_confirmed_defect(self):
  b=board(coverageAnomaly={'droppedNames':['Player']});q=board_quality(b)['dataQuality'];self.assertEqual(q['status'],'degraded');self.assertFalse(next(e for e in q['issues'] if e['code']=='market-count-change')['confirmed'])
 def test_unresolved_identity_retains_valid_offer(self):
  r=row();r['playerId']=None;q=validate_rows([r],GAME,'PTS','fanduel')[0];self.assertEqual(q['decimal'],1.5);self.assertFalse(q['recommendation']['eligible']);self.assertEqual(q['dataQuality']['status'],'incomplete')
 def test_team_game_book_and_metric_mismatch_block_models(self):
  for field,value in [('team','BOS'),('feedTeam','GSW'),('gameId','0022600101'),('book','bet365'),('metric','REB')]:
   r=row();r[field]=value;q=validate_rows([r],GAME,'PTS','fanduel')[0];self.assertTrue(q['dataQuality']['modelBlocked']);self.assertEqual(q['recommendation']['status'],'data-invalid')
 def test_original_identity_error_survives_normalization(self):
  r=row();r['gameId']='0022600101';r=validate_rows([r],GAME,'PTS','fanduel')[0];r['gameId']=GAME['id'];self.assertTrue(validate_rows([r],GAME,'PTS','fanduel')[0]['dataQuality']['modelBlocked'])
 def test_stale_unknown_future_and_withdrawn_prices(self):
  for change in [{'checkedAt':(AT-timedelta(minutes=20)).isoformat()},{'checkedAt':None},{'checkedAt':(AT+timedelta(minutes=5)).isoformat()},{'offerUnavailable':True}]:
   r=row();r.update(change);q=validate_rows([r],GAME,'PTS','fanduel',AT.timestamp())[0];self.assertTrue(q['dataQuality']['modelBlocked']);self.assertFalse(q['recommendation']['eligible']);self.assertEqual(q['decimal'],1.5)
 def test_invalid_odds_and_nonfinite_output_are_json_safe(self):
  for field,value in [('american',0),('decimal',float('nan')),('threshold',True),('decimal',3)]:
   r=row();r[field]=value;q=validate_rows([r],GAME,'PTS','fanduel')[0];self.assertTrue(q['dataQuality']['modelBlocked']);json.dumps(q,allow_nan=False)
  r=row();r['recommendation']['estimatedHit']=float('nan');q=board_quality(board([r]));self.assertFalse(q['rows'][0]['recommendation']['eligible']);json.dumps(q,allow_nan=False)
 def test_bet365_decimal_rounding_is_allowed(self):
  r=row();r.update(book='bet365',decimal=1.77,american=-130);self.assertFalse(validate_rows([r],GAME,'PTS','bet365')[0]['dataQuality']['modelBlocked'])
 def test_duplicate_contracts_preserved_but_not_recommended(self):
  rows=validate_rows([row(),row()],GAME,'PTS','fanduel');self.assertEqual(len(rows),2);self.assertTrue(all(r['dataQuality']['modelBlocked'] for r in rows))
 def test_missing_corrupt_and_mismatched_histories(self):
  self.assertTrue(history_issues(None,'101','2026-27','Regular Season'));self.assertFalse(history_issues(history(),'101','2026-27','Regular Season'))
  for data in [{'games':None},{**history(),'player':{'id':102}},{'games':history()['games']*2}]:self.assertTrue(history_issues(data,'101','2026-27','Regular Season'))
  for field,value in [('PTS',None),('AST',-1),('FG3M',float('nan')),('PRA',99)]:
   h=history();h['games'][0][field]=value;self.assertTrue(history_issues(h,'101','2026-27','Regular Season'))
 def test_empty_season_not_inferred_as_injury_or_failure(self):self.assertFalse(history_issues({'games':[]},'101','2026-27','Regular Season'))
 def test_raw_nba_normalization_cannot_silently_drop_malformed_appearance(self):
  raw={'GAME_ID':'0022600099','GAME_DATE':'2026-10-24','MATCHUP':'LAL @ GSW','MIN':'0:50','PTS':1,'REB':0,'AST':0,'FG3M':0,'STL':0,'BLK':0,'TOV':0};self.assertTrue(raw_nba_audit([raw],'101'))
  for d in [{**raw,'AST':None},{**raw,'GAME_DATE':'tomorrow'},{**raw,'PLAYER_ID':102}]:self.assertFalse(raw_nba_audit([d],'101'))
  self.assertTrue(raw_nba_audit([{'MIN':0}],'101'))
 def test_transient_recovery_does_not_restore_withdrawn_offer(self):
  first=board_quality(board([]));second=board_quality(board());last=board_quality(board([{**row(),'offerUnavailable':True}]));self.assertEqual(len(first['rows']),0);self.assertFalse(second['rows'][0]['dataQuality']['modelBlocked']);self.assertFalse(last['rows'][0]['recommendation']['eligible']);self.assertTrue(last['rows'][0]['offerUnavailable'])
 def test_transition_logs_are_bounded_redacted_and_recovery_visible(self):
  e=Events()
  with self.assertLogs(LOGGER,level='WARNING') as logs:
   e.record('x','model.inference','degraded',['failed'],secret='PRIVATE',exceptionType='ValueError');e.record('x','model.inference','degraded',['failed']);e.record('x','model.inference','healthy')
  self.assertEqual(len(logs.output),2);self.assertNotIn('PRIVATE',''.join(logs.output));self.assertEqual(e.recent()[-1]['status'],'healthy')

class OperationalTests(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);(self.root/'data').mkdir()
 def test_readonly_database_check_success_corruption_and_time_budget(self):
  p=self.root/'data/a.sqlite3'
  with sqlite3.connect(p) as db:db.execute('CREATE TABLE a(x)')
  before=p.read_bytes();self.assertEqual(database_probe(p)['status'],'healthy');self.assertEqual(before,p.read_bytes());self.assertEqual(database_probe(p,budget=-1)['status'],'unknown')
  p.write_bytes(b'not sqlite');self.assertEqual(database_probe(p)['status'],'unavailable');self.assertEqual(p.read_bytes(),b'not sqlite')
 def test_missing_database_and_backups_not_healthy(self):
  self.assertEqual(database_probe(self.root/'missing')['status'],'unavailable');c=backup_checks(self.root,self.root/'backups',self.root/'off.json');self.assertEqual(c[0]['status'],'unavailable');self.assertEqual(c[1]['status'],'unknown')
 def test_empty_sqlite_file_or_missing_required_tables_cannot_be_healthy(self):
  p=self.root/'data/bets.sqlite3';p.touch();self.assertEqual(database_probe(p)['status'],'unavailable');self.assertEqual(p.stat().st_size,0)
  with sqlite3.connect(p) as db:db.execute('CREATE TABLE bets(x)')
  before=p.read_bytes();self.assertEqual(database_probe(p)['status'],'unavailable');self.assertEqual(before,p.read_bytes())
 def test_backup_offhost_freshness_and_missing_generation(self):
  name='daily-20261025T030000Z';folder=self.root/'backups'/name;folder.mkdir(parents=True);(folder/'COMPLETE').touch();(self.root/'data/a.sqlite3').touch();(folder/'a.sqlite3').touch();(folder/'manifest.json').write_text(json.dumps({'createdAt':STAMP,'databases':{'a.sqlite3':{'integrity':'ok'}}}));off=self.root/'off.json';off.write_text(json.dumps({'destination':'Black-Box','generation':name,'backupCreatedAt':STAMP,'verifiedAt':STAMP}));self.assertTrue(all(c['status']=='healthy' for c in backup_checks(self.root,folder.parent,off,AT.timestamp())))
  self.assertTrue(all(c['status']!='healthy' for c in backup_checks(self.root,folder.parent,off,AT.timestamp()+31*3600)))
  (folder/'a.sqlite3').unlink();self.assertEqual(backup_checks(self.root,folder.parent,off,AT.timestamp())[0]['status'],'degraded')
 def test_scheduler_interruption_delayed_settlement_and_recovery(self):
  ops={'status':'running','threadAlive':True,'leaseOwned':True,'lastScheduleSuccess':STAMP};old=(AT-timedelta(hours=1)).isoformat();r=runtime_checks(lambda:ops,[('bets',lambda:{'lastFinishedAt':old})],AT.timestamp());self.assertEqual(r[0]['status'],'healthy');self.assertEqual(r[1]['status'],'degraded')
  ops['leaseOwned']=False;self.assertEqual(runtime_checks(lambda:ops,[],AT.timestamp())[0]['status'],'degraded');ops.update(leaseOwned=True,threadAlive=False);self.assertEqual(runtime_checks(lambda:ops,[],AT.timestamp())[0]['status'],'unavailable');ops['threadAlive']=True;self.assertEqual(runtime_checks(lambda:ops,[],AT.timestamp())[0]['status'],'healthy')
 def test_metadata_detects_archive_failure_and_unsettled_wager_delay(self):
  with sqlite3.connect(self.root/'data/shadow_forecasts.sqlite3') as db:
   db.executescript('CREATE TABLE research_runs(status,finished_at,result,created_at);CREATE TABLE research_scans(checked_at,status);');db.execute('INSERT INTO research_runs VALUES(?,?,?,?)',('failed',STAMP,'{"error":"archive failed"}',STAMP))
  with sqlite3.connect(self.root/'data/bets.sqlite3') as db:
   db.execute('CREATE TABLE bets(payload,settlement,archived,created_at)');db.execute('INSERT INTO bets VALUES(?,?,0,?)',(json.dumps({'legs':[{'startsAt':(AT-timedelta(hours=8)).isoformat()}]}),'{"status":"pending"}',STAMP))
  checks=QualityMonitor(self.root).archival_checks(AT.timestamp());self.assertEqual(checks[0]['status'],'degraded');self.assertEqual(checks[1]['delayedTickets'],1)
 def test_monitor_get_is_cached_and_stale_defaults_unknown(self):
  m=QualityMonitor(self.root,boards=lambda:[board()],backup_root=self.root/'backups',offhost_path=self.root/'off.json');self.assertEqual(m.report()['status'],'unknown')
  r=m.tick();files={p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()};self.assertFalse(r['probabilitiesChanged']);self.assertFalse(r['repairsPerformed']);m.report();m.report();self.assertEqual(files,{p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
  m.cached['generatedAt']=(AT-timedelta(minutes=10)).isoformat();self.assertEqual(m.report()['status'],'unknown')
 def test_archived_count_drop_survives_missing_research_store_and_worker_restart(self):
  from market_coverage import CoverageStore,source_coverage
  store=CoverageStore(self.root/'data/market_coverage.sqlite3')
  def observe(n,stamp):
   rows=[{**row(),'name':f'Player {i}','playerId':str(100+i)} for i in range(n)];raw=[{'name':r['name'],'threshold':20,'validIdentity':True,'validPrice':True} for r in rows];source=source_coverage('fixture','fanduel',GAME,'PTS','event',raw,rows,stamp.isoformat());return store.observe(source,rows,GAME,stamp)
  observe(8,AT);_,anomaly=observe(2,AT+timedelta(seconds=1));self.assertTrue(anomaly)
  checks=QualityMonitor(self.root).archival_checks(AT.timestamp()+2);market=next(c for c in checks if c['stage']=='market.coverage');self.assertEqual(market['status'],'degraded');self.assertFalse(market['anomaly']['offersRestoredFromHistory']);self.assertIn('not a confirmed software defect',market['message'])
 def test_bounded_database_work_is_not_repeated_by_http_or_busy_collection(self):
  for name in ('a','b'):
   with sqlite3.connect(self.root/'data'/f'{name}.sqlite3') as db:db.execute('CREATE TABLE a(x)')
  m=QualityMonitor(self.root,operations=lambda:{'activeJob':'busy'},backup_root=self.root/'backups',offhost_path=self.root/'off.json')
  with patch('quality_monitor.database_probe',return_value={'id':'a','stage':'storage.database','status':'healthy'}) as probe:
   m.tick();probe.assert_not_called();m.operations=lambda:{};m.tick();m.tick();m.report();self.assertEqual(probe.call_count,1)

class IngestionIsolation(unittest.TestCase):
 def test_player_inference_failure_does_not_destroy_other_players_or_prices(self):
  import points_feed as pf
  from market_coverage import board_coverage
  key='quality-fixture';prices={'rows':[{**row(),'name':'Player One'},{**row(),'name':'Player Two'}],'fetchedAt':STAMP};roster={'teams':[{'side':'away','team':GAME['away'],'players':[{'id':'101','name':'Player One'},{'id':'102','name':'Player Two'}]}]};journal=Mock();journal.observe.side_effect=lambda source,rows,game:(board_coverage(source,rows,game),None)
  def model(r,*a,**kw):
   if r['playerId']=='101':raise ArithmeticError('inference failed')
   return {'status':'ready','eligible':True,'estimatedHit':80,'tier':'Review'}
  with patch.dict(pf.JOBS,{key:{'game':GAME,'book':'fanduel','metric':'PTS','rows':[]}},clear=True),patch.object(pf,'load_prices',return_value=prices),patch.object(pf,'FORECAST_STORE',Mock()),patch.object(pf,'CoverageStore',return_value=journal),patch.object(pf,'assess_leg',side_effect=model):
   pf.run_board(key,GAME,AT.date().isoformat(),'2026-27','Regular Season','PTS',lambda _:roster,lambda *_:history(),'',False)
   result=pf.JOBS[key];self.assertEqual(result['status'],'ready');self.assertEqual(len(result['rows']),2);self.assertEqual(result['rows'][0]['recommendation']['status'],'unavailable');self.assertEqual(result['rows'][1]['recommendation']['estimatedHit'],80);self.assertEqual(result['rows'][0]['decimal'],1.5)
 def test_private_http_get_does_not_launch_work_and_preserves_legacy_route(self):
  from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
  from urllib.request import Request,urlopen
  from urllib.error import HTTPError
  from quality_http import attach_quality
  class Base(BaseHTTPRequestHandler):
   def log_message(self,*a):pass
   def send_json(self,data,status=200):
    raw=json.dumps(data).encode();self.send_response(status);self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
   def do_GET(self):self.send_json({'legacy':True})
  with tempfile.TemporaryDirectory() as d:
   handler=attach_quality(Base,Path(d),Mock(context=lambda r,g:r),None);server=ThreadingHTTPServer(('127.0.0.1',0),handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();url=f'http://127.0.0.1:{server.server_port}'
   try:
    with urlopen(url+'/api/data-quality') as r:self.assertEqual(json.load(r)['status'],'unknown')
    self.assertIsNone(handler.quality.thread)
    with self.assertRaises(HTTPError) as e:urlopen(Request(url+'/api/data-quality',headers={'Host':'evil.example'}))
    self.assertEqual(e.exception.code,403)
    with urlopen(url+'/legacy') as r:self.assertTrue(json.load(r)['legacy'])
   finally:server.shutdown();server.server_close();thread.join()
 def test_market_exception_and_archive_write_failure_do_not_abort_other_categories(self):
  from research_markets import MarketScanner
  import points_feed as pf
  def load(key,game,day,season,kind,metric,*args):
   if metric=='PTS':raise ValueError('malformed provider data')
   pf.JOBS[key].update(status='ready',rows=[])
  def archive(detail):
   if detail['metric']=='REB':raise sqlite3.OperationalError('archive read only')
  with patch.object(pf,'run_board',side_effect=load):
   boards,coverage=MarketScanner(lambda *_:None,lambda *_:None).scan([GAME],AT.date().isoformat(),'2026-27','Regular Season','fanduel',{'marketTimeoutSeconds':10,'minimumLeadSeconds':0,'marketWorkers':1},on_result=archive)
  self.assertEqual(len(boards),4);self.assertEqual(len(coverage),4);by={c['metric']:c for c in coverage};self.assertEqual(by['PTS']['status'],'failed');self.assertEqual(by['REB']['failureStage'],'research.scan-archive');self.assertTrue(by['REB']['archiveFailed']);self.assertIn('FG3M',by)
 def test_actual_nba_loader_cooldown_bounds_retries_then_recovers(self):
  # Execute the actual function in a fixture namespace; importing server.py
  # would initialize authoritative stores. No production service is started.
  from analytics import normalize
  root=Path(__file__).resolve().parents[1];tree=ast.parse((root/'server.py').read_text());node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='fetch_log')
  clock=[AT.timestamp()];endpoint=Mock(side_effect=RuntimeError('transient'));raw={'GAME_ID':'0022600099','GAME_DATE':'2026-10-24','MATCHUP':'LAL @ GSW','MIN':30,'PTS':20,'REB':5,'AST':6,'FG3M':2,'STL':0,'BLK':0,'TOV':0};retry={}
  with tempfile.TemporaryDirectory() as d:
   ns=dict(CACHE=Path(d),ROOT=Path(d),threading=threading,LOCK_GUARD=threading.Lock(),LOCKS={},NBA_HISTORY_RETRY_AT=retry,UPSTREAM_LOCK=threading.Lock(),time=SimpleNamespace(time=lambda:clock[0]),json=json,math=math,datetime=datetime,timezone=timezone,current_season=lambda:'2026-27',TIMEOUT=1,playergamelog=SimpleNamespace(PlayerGameLog=endpoint),PLAYER_MAP={'101':{'id':101}},normalize=normalize,auxiliary=lambda rows:{},role_auxiliary=lambda rows:{},EVENTS=Mock(),raw_nba_audit=raw_nba_audit,quarantine_nba=quarantine_nba)
   exec(compile(ast.Module(body=[node],type_ignores=[]),'actual-fetch-log-fixture','exec'),ns)
   for _ in range(3):
    with self.assertRaises(RuntimeError):ns['fetch_log']('101','2026-27','Regular Season')
   self.assertEqual(endpoint.call_count,1)
   clock[0]+=61;endpoint.side_effect=None;endpoint.return_value=SimpleNamespace(get_normalized_dict=lambda:{'PlayerGameLog':[raw]});result=ns['fetch_log']('101','2026-27','Regular Season');self.assertEqual(len(result['games']),1);self.assertFalse(retry);self.assertEqual(endpoint.call_count,2)
 def test_frozen_probability_models_and_objectives_are_byte_identical(self):
  root=Path(__file__).resolve().parents[1];frozen=json.loads((root/'deploy/artifacts.json').read_text())['frozenFiles']
  for name,sha in frozen.items():self.assertEqual(hashlib.sha256((root/name).read_bytes()).hexdigest(),sha,name)
  expected=json.loads((root/'docs/data-quality-source-hashes.json').read_text())['protectedOptimizerHashes']
  for name,sha in expected.items():self.assertEqual(hashlib.sha256((root/name).read_bytes()).hexdigest(),sha,name)
if __name__=='__main__':unittest.main()
