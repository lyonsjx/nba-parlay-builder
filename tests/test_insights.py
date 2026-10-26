from compact_player_rows_audit_guard import before_compact_player_rows
import unittest,tempfile,json,sqlite3,hashlib,threading
from pathlib import Path
from datetime import datetime,timezone
from insights import Insights,last_night
R=Path(__file__).resolve().parents[1];NOW=datetime(2026,10,24,23,tzinfo=timezone.utc)
class InsightTests(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);(self.root/'web/postgame-data').mkdir(parents=True);(self.root/'data').mkdir();(self.root/'docs').mkdir()
 def tearDown(self):self.tmp.cleanup()
 def write(self,path,v):p=self.root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v))
 def health(self,h):
  with sqlite3.connect(self.root/'data/forecasts.sqlite3') as db:db.execute('CREATE TABLE IF NOT EXISTS mh_meta(key TEXT PRIMARY KEY,payload TEXT)');db.execute('INSERT OR REPLACE INTO mh_meta VALUES (?,?)',('report',json.dumps(h)))
 def report(self):return Insights(self.root,clock=lambda:NOW).report()
 def test_missing_data_never_healthy_or_losses(self):
  r=self.report();self.assertTrue(r['readOnly']);self.assertFalse(r['results']['available']);self.assertTrue(r['stale']);self.assertEqual(r['cards'][0]['label'],'Data unavailable');self.assertFalse(any('Healthy'==c['label'] for c in r['cards']))
 def test_tiny_dependent_sample_is_not_evidence_of_health(self):
  self.health({'complete':True,'generatedAt':NOW.isoformat(),'registry':[{'modelId':'season-blend-v1','version':'v1','integrity':{'ok':True}}],'individual':{'overall':{'n':10000,'dates':2,'blocks':1,'predicted':.8,'observed':.75}},'joint':{'settled':999},'overview':{'jointDates':2}})
  r=self.report();self.assertEqual(r['cards'][0]['label'],'Insufficient evidence');self.assertEqual(r['cards'][0]['evidence']['gameDates'],2);self.assertEqual(r['cards'][0]['evidence']['independentBlocks'],1);self.assertEqual(r['cards'][1]['influence'],'SHADOW')
 def test_actual_wagers_only_yesterday_no_fallback_missing_as_loss(self):
  def row(id,**kw):return dict(sourceId=id,id=id,kind='wager',date='2026-10-23',archived=False,outcome='lost',legCount=6,wonLegs=5,missedLegs=1,nearMiss=1,confirmedPayout=None,**kw)
  a=row('a');b=row('b');b['outcome']='ungradable';b['missedLegs']=0
  shadow=row('c');shadow['kind']='pilot';archive=row('d');archive['archived']=True;old=row('e');old['date']='2026-10-22'
  r,c=last_night({'tickets':[a,a,b,shadow,archive,old]},{'generatedAt':NOW.isoformat()},NOW)
  self.assertEqual((r['placed'],r['settled'],r['lost'],r['pendingOrUngradable']),(2,1,1,1));self.assertEqual(r['confirmedReturned'],0);self.assertEqual(r['gradedLegs'],6)
 def test_confirmed_refund_does_not_require_gradable_nba_appearance(self):
  row=dict(sourceId='void',kind='wager',date='2026-10-23',outcome='ungradable',legCount=6,wonLegs=3,missedLegs=0,confirmedPayout=25)
  r,_=last_night({'tickets':[row]},{},NOW)
  self.assertEqual((r['settled'],r['lost'],r['pendingOrUngradable']),(0,0,1));self.assertEqual((r['confirmedPayoutCount'],r['confirmedReturned']),(1,25))
 def test_collection_live_input_is_separate_from_shadow_model_influence(self):
  r=Insights(self.root,operations=lambda:{'status':'running','leaseOwned':True},clock=lambda:NOW).report();c=next(c for c in r['cards'] if c['id']=='automatic');self.assertEqual(c['influence'],'ACTIVE');self.assertIn('experimental models remain shadow-only',c['whatCourtsideIsDoing'])
 def test_cache_invalidates_after_saved_settlement(self):
  s=Insights(self.root,clock=lambda:NOW);a=s.report();self.assertIs(a,s.report());self.write('web/postgame-data/index.json',{'tickets':[]});b=s.report();self.assertIsNot(a,b);self.assertEqual(a['results']['date'],'2026-10-23')
 def test_source_hash_drift_does_not_silently_claim_verified(self):
  self.write('docs/courtside-influence-map.json',{'components':[{'id':'test','sourceHashes':{'not-there.py':'x'},'classification':'ACTIVE'}]});r=self.report();self.assertFalse(r['auditVerified']);self.assertEqual(r['cards'][0]['id'],'integrity')
 def test_all_classifications_and_real_reader_evidence(self):
  d=json.loads((R/'docs/courtside-influence-map.json').read_text());rows={r['id']:r for r in d['components']};self.assertEqual(rows['bayesian']['classification'],'ACTIVE');self.assertTrue(rows['bayesian']['individualProbabilities']);self.assertEqual(rows['hybrid']['classification'],'SHADOW');self.assertFalse(rows['hybrid']['recommendations']);self.assertEqual(rows['contextual']['classification'],'RESEARCH');self.assertTrue(rows['contextual']['disconnected']['remainIsolated']);self.assertEqual(rows['postgame']['classification'],'MONITORING');self.assertEqual(rows['archive']['classification'],'DATA COLLECTION');self.assertFalse(rows['archive']['recommendations']);self.assertEqual(rows['old-lab-ui']['classification'],'INACTIVE')
  for row in rows.values():self.assertTrue(row['sourceFiles'],row['id']);self.assertTrue(row['evidence']);self.assertTrue(row['downstreamConsumers'])
 def test_historical_sources_category_uncertainty_and_no_activation(self):
  evidence=json.loads((R/'docs/courtside-insights-evidence.json').read_text());self.write('docs/courtside-insights-evidence.json',evidence);r=self.report();c=next(c for c in r['cards'] if c['id']=='contextual-milestones');self.assertIn('AST',c['whatHappened']);self.assertNotIn('PTS, REB',c['whatHappened']);self.assertEqual(c['evidence']['sampleSize']['AST'],7995);self.assertEqual(c['evidence']['gameDates']['AST'],164);self.assertEqual(c['influence'],'RESEARCH');self.assertEqual(evidence['studies']['expected-minutes']['categories']['FG3M']['label'],'Insufficient evidence');self.assertIn('not a fresh',evidence['historicalWarning']);self.assertFalse(evidence['challengers']['activeFourModelPilotChanged'])
  for s in evidence['studies'].values():self.assertEqual(hashlib.sha256((R/s['source']).read_bytes()).hexdigest(),s['sha256'])
 def test_read_only_no_disk_changes_on_get(self):
  self.health({'generatedAt':NOW.isoformat()});before={str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()};self.report();after={str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()};self.assertEqual(before,after)
 def test_private_read_only_http_and_no_mutation_interface(self):
  from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
  from urllib.request import Request,urlopen
  from urllib.error import HTTPError
  from insights_http import attach_insights
  class Base(BaseHTTPRequestHandler):
   def log_message(self,*a):pass
   def send_json(self,data,status=200):
    body=json.dumps(data).encode();self.send_response(status);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
   def do_GET(self):self.send_json({'legacy':True})
  handler=attach_insights(Base,self.root);http=ThreadingHTTPServer(('127.0.0.1',0),handler);thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start();url='http://127.0.0.1:'+str(http.server_port)
  try:
   with urlopen(url+'/api/insights') as response:self.assertTrue(json.load(response)['readOnly'])
   with self.assertRaises(HTTPError) as denied:urlopen(Request(url+'/api/insights',headers={'Host':'evil.example'}))
   self.assertEqual(denied.exception.code,403)
   with self.assertRaises(HTTPError) as denied:urlopen(Request(url+'/api/insights',data=b'{}'))
   self.assertEqual(denied.exception.code,501)
   with urlopen(url+'/legacy') as response:self.assertTrue(json.load(response)['legacy'])
  finally:http.shutdown();http.server_close();thread.join()
 def test_all_protected_runtime_unchanged(self):
  authorized=json.loads((R/'reports/automatic-boost-refresh/approved-refresh-hashes.json').read_text())
  release=json.loads((R/'reports/deployment-sync/approved-source-hashes.json').read_text())
  for file,sha in json.loads((R/'reports/courtside-insights/protected-runtime.json').read_text()).items():
   quality={**json.loads((R/'docs/data-quality-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/parlay-lab-redesign-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/adaptive-pricing-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/betlog-financial-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/daily-briefing-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/game-lab-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/live-sgp-tracker-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/player-explorer-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/sgp-playground-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/courtside-replay-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/milestone-heatmaps-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/time-to-milestone-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/bet-log-request-source-hashes.json').read_text())['sourceHashes']}
   quality.update(json.loads((R/'docs/application-stability-source-hashes.json').read_text())['sourceHashes'])
   quality.update(json.loads((R/'docs/mobile-performance-source-hashes.json').read_text())['sourceHashes'])
   quality.update(json.loads((R/'docs/material3-source-hashes.json').read_text())['sourceHashes'])
   quality.update(json.loads((R/'docs/selected-game-timeout-source-hashes.json').read_text())['sourceHashes'])
   quality.update(json.loads((R/'docs/github-setup-source-hashes.json').read_text())['sourceHashes'])
   quality.update(json.loads((R/'docs/visual-refinement-source-hashes.json').read_text())['sourceHashes'])
   quality.update(json.loads((R/'docs/ux-intelligence-source-hashes.json').read_text())['sourceHashes'])
   quality.update(json.loads((R/'docs/automatic-pl-source-hashes.json').read_text())['sourceHashes'])
   quality.update(json.loads((R/'docs/slate-rollover-source-hashes.json').read_text())['sourceHashes'])
   if file in quality:
    self.assertEqual(hashlib.sha256(before_compact_player_rows(file,(R/file).read_bytes())).hexdigest(),quality[file],file);continue
   from feed_recovery_audit_guard import before_feed_recovery
   self.assertEqual(hashlib.sha256(before_feed_recovery(file,(R/file).read_bytes())).hexdigest(),json.loads((R/'docs/portfolio-risk-source-hashes.json').read_text())['sourceHashes'].get(file,json.loads((R/'docs/role-monitor-source-hashes.json').read_text())['sourceHashes'].get(file,json.loads((R/'docs/pregame-intelligence-source-hashes.json').read_text())['sourceHashes'].get(file,release[file] if file in ('web_assets.py','tests/test_model_health.py') else authorized[file] if file in ('slate_boost.py','parlay_service.py','web/slate-boost.js') else sha))),file)
 def test_exact_authorized_presentation_scope(self):
  authorized=json.loads((R/'reports/automatic-boost-refresh/approved-refresh-hashes.json').read_text())
  release=json.loads((R/'reports/deployment-sync/approved-source-hashes.json').read_text())
  for file,sha in json.loads((R/'reports/courtside-insights/approved-presentation-hashes.json').read_text()).items():
   actual=(R/file).read_bytes()
   if file=='README.md':
    from mobile_performance_audit_guard import before_mobile_performance
    actual=before_mobile_performance(file,actual)
    # This research permits one exact appended block. Original presentation
    # bytes still have to match the prior release; old manifests stay intact.
    for name in ('application-stability-readme-audit.json','time-to-milestone-readme-audit.json','milestone-heatmaps-readme-audit.json','courtside-replay-readme-audit.json','sgp-playground-readme-audit.json','player-explorer-readme-audit.json','live-sgp-tracker-readme-audit.json','game-lab-readme-audit.json','daily-briefing-readme-audit.json','strategy-simulation-readme-audit.json','recommendation-quality-readme-audit.json','betlog-financial-readme-audit.json','adaptive-pricing-readme-audit.json','parlay-lab-redesign-readme-audit.json','data-quality-readme-audit.json','recommendation-replay-readme-audit.json','portfolio-risk-readme-audit.json','role-monitor-readme-audit.json','model-disagreement-readme-audit.json'):
     audit=json.loads((R/'docs'/name).read_text());suffix=audit['appendedText'].encode()
     self.assertTrue(suffix and actual.endswith(suffix));self.assertEqual(hashlib.sha256(actual).hexdigest(),audit['currentSha256'])
     self.assertEqual(hashlib.sha256(suffix).hexdigest(),audit['appendedSha256']);actual=actual[:-len(suffix)]
     self.assertEqual(hashlib.sha256(actual).hexdigest(),audit['priorSha256'])
   quality={**json.loads((R/'docs/data-quality-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/parlay-lab-redesign-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/adaptive-pricing-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/betlog-financial-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/daily-briefing-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/game-lab-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/live-sgp-tracker-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/player-explorer-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/sgp-playground-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/courtside-replay-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/milestone-heatmaps-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/time-to-milestone-source-hashes.json').read_text())['sourceHashes'],**json.loads((R/'docs/bet-log-request-source-hashes.json').read_text())['sourceHashes']}
   quality.update(json.loads((R/'docs/application-stability-source-hashes.json').read_text())['sourceHashes'])
   quality.update(json.loads((R/'docs/mobile-performance-source-hashes.json').read_text())['sourceHashes'])
   quality.update(json.loads((R/'docs/material3-source-hashes.json').read_text())['sourceHashes'])
   quality.update(json.loads((R/'docs/selected-game-timeout-source-hashes.json').read_text())['sourceHashes'])
   quality.update(json.loads((R/'docs/github-setup-source-hashes.json').read_text())['sourceHashes'])
   quality.update(json.loads((R/'docs/visual-refinement-source-hashes.json').read_text())['sourceHashes'])
   quality.update(json.loads((R/'docs/ux-intelligence-source-hashes.json').read_text())['sourceHashes'])
   quality.update(json.loads((R/'docs/automatic-pl-source-hashes.json').read_text())['sourceHashes'])
   quality.update(json.loads((R/'docs/slate-rollover-source-hashes.json').read_text())['sourceHashes'])
   if file!='README.md' and file in quality:
    self.assertEqual(hashlib.sha256(before_compact_player_rows(file,actual)).hexdigest(),quality[file],file);continue
   self.assertEqual(hashlib.sha256(actual).hexdigest(),json.loads((R/'docs/portfolio-risk-source-hashes.json').read_text())['sourceHashes'].get(file,json.loads((R/'docs/role-monitor-source-hashes.json').read_text())['sourceHashes'].get(file,json.loads((R/'docs/pregame-intelligence-source-hashes.json').read_text())['sourceHashes'].get(file,release[file] if file in ('server.py','tests/test_slate_boost.py','tests/test_postgame.py','README.md') else sha))),file)
if __name__=='__main__':unittest.main()
