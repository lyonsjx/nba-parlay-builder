import copy,gzip,json,sqlite3,tempfile,unittest
from pathlib import Path
from datetime import datetime,timezone,timedelta
from unittest.mock import patch,Mock
from points import match_players as frozen_match
from player_identity import match_players,IDENTITY_VERSION
from market_coverage import source_coverage,board_coverage,provider_state,CoverageStore,stored_profiles
import fanline_feed as fd,moviodds_feed as mv,points_feed as pf
from test_fanline_feed import GAME,market,NOW,EPOCH,payload,response
from test_moviodds import quote,fixture
CURRENT=datetime.now(timezone.utc);AT=CURRENT.isoformat()
def rows(n,book='fanduel',team='CHI'):
 return [{'id':str(i),'name':'Player '+str(i),'sportsbookName':'Player '+str(i),'playerId':str(100+i),'team':team,'metric':'PTS','threshold':10,'book':book,'american':-200,'decimal':1.5,'startsAt':(CURRENT+timedelta(hours=3)).isoformat(),'checkedAt':AT,'recommendation':{'eligible':i%2==0}} for i in range(n)]
def source(n,**extra):
 raw=[{'name':'Player '+str(i),'threshold':10,'validPrice':True,'validIdentity':True,'active':True} for i in range(n)];return {**source_coverage('test','fanduel',GAME,'PTS','123',raw,rows(n),AT),**extra}
class IdentityTests(unittest.TestCase):
 def test_affected_legacy_and_explicit_old_identity_caches_require_reload(self):
  from player_identity import identity_cache_current
  from parlay_service import board_verified
  from test_parlay_service import game,board,NOW as at
  g=game();b=board(g,'PTS','bet365')
  self.assertTrue(identity_cache_current(b));self.assertTrue(board_verified(b,g,'2026-10-23','2026-27','Regular Season','bet365','PTS',at))
  for extra in ({'identityVersion':'old'},{'unmatched':21},{'rows':[{'name':'Alexandre Sarr','playerId':None}]}):
   legacy={**b,**extra};self.assertFalse(identity_cache_current(legacy));self.assertFalse(board_verified(legacy,g,'2026-10-23','2026-27','Regular Season','bet365','PTS',at))
  self.assertTrue(identity_cache_current({**b,'identityVersion':IDENTITY_VERSION}))
 def test_research_scanner_reloads_explicit_old_identity_versions(self):
  from research_markets import MarketScanner
  game={**GAME,'startsAt':(CURRENT+timedelta(hours=3)).isoformat()};prior={(game['id'],m):{'status':'ready','board':{'identityVersion':'old','rows':rows(2)}} for m in ('PTS','REB','AST','FG3M')}
  def run(key,g,day,season,kind,metric,*args):
   pf.JOBS[key].update(status='ready',identityVersion=IDENTITY_VERSION,rows=[{**r,'gameId':g['id'],'metric':metric} for r in rows(2)])
  with patch.object(pf,'run_board',side_effect=run) as load:
   boards,_=MarketScanner(lambda *_:None,lambda *_:None).scan([game],CURRENT.date().isoformat(),'2026-27','Regular Season','fanduel',{'minimumLeadSeconds':0,'marketTimeoutSeconds':5,'marketWorkers':1},prior=prior)
   self.assertEqual(load.call_count,4);self.assertTrue(all(b['identityVersion']==IDENTITY_VERSION for b in boards))
 def test_verified_sarr_alias_keeps_original_and_opaque_ids(self):
  teams=[{'team':{'id':'1610612764','abbreviation':'WAS'},'players':[{'id':'1642259','name':'Alex Sarr'}]}];r=match_players([{'name':'Alexandre Sarr','feedTeam':'WAS','sourceSelectionId':'book-opaque'}],teams)[0]
  self.assertEqual(r['playerId'],'1642259');self.assertEqual(r['name'],'Alex Sarr');self.assertEqual(r['sportsbookName'],'Alexandre Sarr');self.assertEqual(r['sourceSelectionId'],'book-opaque');self.assertEqual(r['identityMethod'],'verified-nba-id-alias');self.assertIsNone(frozen_match([{'name':'Alexandre Sarr'}],teams)[0]['playerId'])
 def test_alias_requires_verified_canonical_id_in_roster_and_correct_team(self):
  teams=[{'team':{'id':'W','abbreviation':'WAS'},'players':[{'id':'wrong','name':'Alex Sarr'}]}];self.assertIsNone(match_players([{'name':'Alexandre Sarr'}],teams)[0]['playerId']);teams[0]['players'][0]['id']='1642259';self.assertIsNone(match_players([{'name':'Alexandre Sarr','feedTeam':'CHI'}],teams)[0]['playerId'])
 def test_suffix_accent_punctuation_bench_two_way_trade_and_ambiguity(self):
  teams=[{'team':{'id':'t','abbreviation':'CHI'},'players':[{'id':'101','name':'Bobby Portis Jr.','starter':False},{'id':'102','name':'Dennis Schröder','twoWay':True},{'id':'103','name':"Kel'el Ware",'traded':True}]}]
  rs=match_players([{'name':n,'feedTeam':'CHI'} for n in ['Bobby Portis','Dennis Schroder','Kel-el Ware','Unknown Person']],teams);self.assertEqual([r['playerId'] for r in rs],['101','102','103',None]);self.assertEqual(rs[-1]['identityReason'],'Model estimate unavailable — identity not verified.');self.assertEqual(rs[-1]['team'],'CHI');self.assertEqual(len(rs),4)
  teams[0]['players'].append({'id':'104','name':'Bobby Portis Sr.'});self.assertEqual(match_players([{'name':'Bobby Portis'}],teams)[0]['identityStatus'],'ambiguous')
class ProviderTests(unittest.TestCase):
 def test_more_than_twenty_players_multiple_targets_no_parser_cap(self):
  markets=[]
  for target in (10,15):
   m=market(f'TO_SCORE_{target}+_POINTS',f'To Score {target}+ Points');m['selections']=[{'selection_id':str(1000+i),'name':'Player '+str(i),'american':-200,'status':'ACTIVE'} for i in range(26)];markets.append(m)
  parsed,event,_=fd.normalize(markets,GAME,'PTS',NOW);self.assertEqual(len(parsed),52);c=fd.coverage_for(markets,GAME,'PTS',NOW,parsed);self.assertEqual(c['counts']['rawPlayers'],26);self.assertEqual(c['counts']['parsedPlayers'],26);self.assertEqual(c['status'],'unknown')
  qs=[quote(metric='REB',target=str(t),line='Player '+str(i),sel_id=str(i*100+t)) for i in range(25) for t in (3,5)];parsed=mv.normalize_milestones(fixture(quotes=qs),'REB',NOW);self.assertEqual(len(parsed),50);self.assertEqual(mv.coverage_for(fixture(quotes=qs),'REB',NOW,parsed)['counts']['parsedPlayers'],25)
 def test_partial_pagination_signals_preserve_received_offers_without_claiming_complete(self):
  m=market();rs=fd.normalize([m],GAME,'PTS',NOW)[0]
  for meta in [{'has_more':True},{'next_cursor':'next'},{'truncated':True},{'failedPages':1}]:self.assertEqual(fd.coverage_for([m],GAME,'PTS',NOW,rs,meta)['status'],'partial')
  self.assertEqual(provider_state({'match_count':20,'catalog_matches':21},20)[0],'unknown')
  self.assertEqual(provider_state({'verifiedCompletenessEvidence':{'scope':'requested-market','expectedContracts':3,'pages':2,'loadedPages':2}},3)[0],'complete');self.assertEqual(provider_state({'verifiedCompletenessEvidence':{'scope':'requested-market','expectedContracts':3,'pages':2,'loadedPages':1}},3)[0],'partial')
 def test_unpriced_suspended_missing_and_out_of_policy_diagnosed(self):
  m=market();m['selections'] += [{'name':'Unknown','selection_id':'33','american':None,'status':'ACTIVE'}];rs=fd.normalize([m],GAME,'PTS',NOW)[0];c=fd.coverage_for([m],GAME,'PTS',NOW,rs);self.assertEqual(c['counts']['rawPlayers'],2);self.assertEqual(c['counts']['parsedPlayers'],1);self.assertEqual(c['counts']['unpricedOrInvalidContracts'],1)
  suspended=market(status='SUSPENDED');rs=fd.normalize([suspended],GAME,'PTS',NOW)[0];self.assertTrue(rs[0]['offerUnavailable']);self.assertEqual(fd.coverage_for([suspended],GAME,'AST',NOW,[])['status'],'unavailable')
  bad=market('TO_SCORE_12+_POINTS','To Score 12+ Points');self.assertEqual(fd.coverage_for([bad],GAME,'PTS',NOW,[])['counts']['outsideConfiguredMilestones'],1)
 def test_recorded_both_games_match_raw_parser_and_identity_counts(self):
  root=Path(__file__).resolve().parents[1]/'reports/market-coverage-audit/evidence';f=json.loads((root/'raw-fanlinewire.json').read_text());v=json.loads((root/'raw-moviodds.json').read_text())
  expected={'0022600106':{'fanduel':[12,10,7,11],'bet365':[9,9,9,9]},'0022600104':{'fanduel':[13,13,12,10],'bet365':[10,10,10,9]}}
  for g in json.loads((root/'manifest.json').read_text())['games']:
   teams=[{'side':side,'team':g[side],**json.loads((root/'rosters'/f'roster_{g[side]["id"]}_2026-27.json').read_text())} for side in ('away','home')]
   for book in ('fanduel','bet365'):
    for i,metric in enumerate(('PTS','REB','AST','FG3M')):
     rs=fd.normalize(f['data']['markets'],g,metric,f['fetchedAt'])[0] if book=='fanduel' else mv.normalize_milestones(mv.matching_fixture(v,g),metric,v['server_time']);resolved=match_players(rs,teams);self.assertEqual(len({r['name'] for r in rs}),expected[g['id']][book][i]);self.assertEqual(len(resolved),len(rs));self.assertTrue(all(r['playerId'] for r in resolved))
class JournalTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.store=CoverageStore(Path(self.tmp.name)/'coverage.db')
 def test_drop_preserves_both_snapshots_team_anomaly_and_no_resurrection(self):
  old,_=self.store.observe(source(24),rows(24),GAME,CURRENT);new,anomaly=self.store.observe(source(8,sourceEpoch=CURRENT.timestamp()+1,sourceHash='new'),rows(8),GAME,CURRENT);self.assertIn('Player count fell by at least 50%',anomaly['reasons']);self.assertFalse(anomaly['offersRestoredFromHistory']);self.assertEqual(len(anomaly['droppedNames']),16)
  with self.store.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM snapshots').fetchone()[0],2);self.assertEqual(len(json.loads(gzip.decompress(db.execute('SELECT raw_gzip FROM snapshots LIMIT 1').fetchone()[0]))),24)
  self.assertEqual(stored_profiles(self.store.path,'fanduel',GAME['id'])['PTS']['counts']['cachedPlayers'],8)
 def test_older_partial_does_not_replace_latest_pointer_and_suspensions_never_restore(self):
  self.store.observe(source(22),rows(22),GAME,CURRENT);_,a=self.store.observe(source(5,sourceEpoch=CURRENT.timestamp()-1,status='partial'),rows(5),GAME,CURRENT);self.assertTrue(any('Out-of-order' in r for r in a['reasons']));self.assertEqual(stored_profiles(self.store.path,'fanduel',GAME['id'])['PTS']['counts']['cachedPlayers'],22)
  rs=[{**r,'offerUnavailable':True} for r in rows(22)];p,a=self.store.observe(source(22,sourceEpoch=CURRENT.timestamp()+1),rs,GAME,CURRENT);self.assertEqual(p['counts']['availablePlayers'],0);self.assertEqual(p['status'],'unavailable');self.assertTrue(all(not p['available'] for p in p['players']))
 def test_identity_failure_stale_prices_and_retry_bound(self):
  self.store.observe(source(12),rows(12),GAME,CURRENT);rs=rows(12);rs[0]['playerId']=None;_,a=self.store.observe(source(12,sourceEpoch=CURRENT.timestamp()+1),rs,GAME,CURRENT);self.assertIn('Identity-resolution failures increased',a['reasons']);self.assertTrue(self.store.claim_retry('fanduel',GAME['id'],'PTS',now=100));self.assertFalse(self.store.claim_retry('fanduel',GAME['id'],'PTS',now=399));self.assertTrue(self.store.claim_retry('fanduel',GAME['id'],'PTS',now=401));self.store.retry_result(a['id'],{'status':'same-source-snapshot'})
  p=board_coverage(source(12),[{**r,'checkedAt':(CURRENT-timedelta(minutes=20)).isoformat()} for r in rs],GAME,CURRENT);self.assertEqual(p['counts']['availablePlayers'],0)
 def test_current_offer_counts_respect_live_phase_two_minute_limit_and_final(self):
  live={**rows(1,'bet365')[0],'startsAt':(CURRENT-timedelta(minutes=5)).isoformat(),'gameStatus':2}
  self.assertEqual(board_coverage(source(1),[live],GAME,CURRENT)['counts']['availablePlayers'],1)
  for changes in ({'checkedAt':(CURRENT-timedelta(minutes=3)).isoformat()},{'checkedAt':(CURRENT-timedelta(minutes=6)).isoformat()},{'gameStatus':3}):
   self.assertEqual(board_coverage(source(1),[{**live,**changes}],GAME,CURRENT)['counts']['availablePlayers'],0)
 def test_version_invalidation_and_readonly_metadata_isolation(self):
  key=pf.job_key(GAME['id'],'2026-10-23','2025-26','Regular Season','PTS','fanduel');job={'game':GAME,'book':'fanduel','metric':'PTS','status':'ready','finishedAt':0,'identityVersion':'old','rows':[]}
  with patch.dict(pf.JOBS,{key:job},clear=True):self.assertIsNone(pf.peek_board(GAME['id'],'2026-10-23','2025-26','Regular Season'))
  with patch.object(pf,'ROOT',Path(self.tmp.name)),patch.dict(pf.JOBS,{},clear=True),patch.object(pf,'get_board') as load:
   self.assertEqual(pf.coverage_report(GAME['id'],'bet365')['categories'],{});load.assert_not_called()
 def test_suspension_is_an_investigation_trigger_with_explicit_provider_status(self):
  self.store.observe(source(22),rows(22),GAME,CURRENT);rs=[{**r,'offerUnavailable':True} for r in rows(22)];s=source(22,sourceEpoch=CURRENT.timestamp()+1);s['raw']=[{**r,'active':False} for r in s['raw']];p,a=self.store.observe(s,rs,GAME,CURRENT);self.assertIn('Currently available player count fell by at least 50%',a['reasons']);self.assertIn('Explicitly suspended',a['withdrawalStatus'])
 def test_derived_phase_unavailability_is_not_claimed_as_provider_withdrawal(self):
  self.store.observe(source(22),rows(22),GAME,CURRENT);_,a=self.store.observe(source(22,sourceEpoch=CURRENT.timestamp()+1),[{**r,'offerUnavailable':True} for r in rows(22)],GAME,CURRENT);self.assertTrue(a['withdrawalStatus'].startswith('Unknown;'));self.assertEqual(a['droppedNames'],[])
 def test_ingestion_unmatched_offers_remain_visible_and_model_free(self):
  p=[{'name':'Unverified Fixture','metric':'PTS','threshold':10,'book':'fanduel','american':-200,'decimal':1.5,'breakEven':100/1.5}];key='coverage-unmatched-fixture';game={**GAME,'startsAt':(CURRENT+timedelta(hours=3)).isoformat()}
  with patch.dict(pf.JOBS,{key:{}},clear=True),patch.object(pf,'CoverageStore',return_value=self.store),patch.object(pf,'load_prices',return_value={'rows':p,'fetchedAt':AT}),patch.object(pf,'FORECAST_STORE',Mock()):
   pf.run_board(key,game,CURRENT.date().isoformat(),'2025-26','Regular Season','PTS',lambda *_:{'teams':[]},lambda *_:self.fail('Unverified identity must never request NBA history'),' ',False)
   job=pf.JOBS[key];self.assertEqual(job['status'],'ready');self.assertEqual(len(job['rows']),1);self.assertIsNone(job['rows'][0]['playerId']);self.assertFalse(job['rows'][0]['recommendation']['eligible']);self.assertEqual(job['coverage']['counts']['unmatchedPlayers'],1)
 def test_bounded_refresh_accepts_new_confirmation_even_when_prices_are_identical(self):
  key='coverage-refresh-fixture';game={**GAME,'startsAt':(CURRENT+timedelta(hours=3)).isoformat()};r={'name':'Unverified Fixture','metric':'PTS','threshold':10,'book':'fanduel','american':-200,'decimal':1.5,'breakEven':100/1.5}
  before={'rows':[r],'fetchedAt':AT,'coverage':source(1,sourceHash='same',sourceEpoch=CURRENT.timestamp())};after={**before,'coverage':source(1,sourceHash='same',sourceEpoch=CURRENT.timestamp()+1)};journal=Mock();journal.observe.side_effect=[({}, {'id':'anomaly'}),({},None)];journal.claim_retry.return_value=True
  with patch.dict(pf.JOBS,{key:{}},clear=True),patch.object(pf,'CoverageStore',return_value=journal),patch.object(pf,'load_prices',side_effect=[before,after,after]) as load:
   pf.run_board(key,game,CURRENT.date().isoformat(),'2025-26','Regular Season','PTS',lambda *_:{'teams':[]},lambda *_:self.fail('No unverified history'),' ',False)
   self.assertEqual(pf.JOBS[key]['status'],'ready');self.assertEqual(load.call_count,3);self.assertFalse(load.call_args_list[1].args[3]);self.assertEqual(journal.claim_retry.call_count,1);self.assertEqual(journal.retry_result.call_args.args[1]['status'],'new-source-snapshot')

class TransportTests(unittest.TestCase):
 def test_retry_after_preserves_long_waits_and_http_dates(self):
  from market_coverage import retry_delay
  from email.utils import format_datetime
  self.assertEqual(retry_delay(Mock(headers={'Retry-After':'3600'}),60,now=1000),3600)
  self.assertEqual(retry_delay(Mock(headers={'Retry-After':format_datetime(datetime.fromtimestamp(4600,timezone.utc),usegmt=True)}),60,now=1000),3600)
  self.assertEqual(retry_delay(Mock(headers={'Retry-After':'bad'}),600,now=1000),600)
  self.assertEqual(retry_delay(Mock(headers={'Retry-After':'NaN'}),600,now=1000),600)
 def test_moviodds_rate_limits_and_timeout_share_bounded_backoff(self):
  import requests
  for error in ('rate','timeout'):
   with tempfile.TemporaryDirectory() as d,patch.object(mv,'CACHE',Path(d)):
    response=Mock(status_code=429,headers={'Retry-After':'120'})
    with patch.object(mv.requests,'get',side_effect=requests.Timeout() if error=='timeout' else None,return_value=response) as get:
     for i in range(2):
      with self.assertRaises(RuntimeError):mv._payload(True,False)
     self.assertEqual(get.call_count,1);self.assertGreater(json.loads((Path(d)/'retry_status.json').read_text())['retryAt'],__import__('time').time())
 def test_exact_repeated_transport_records_deduplicate_but_conflicting_ids_stay_rejected(self):
  m=market();self.assertEqual(len(fd.normalize([m,copy.deepcopy(m)],GAME,'PTS',NOW)[0]),1);other=copy.deepcopy(m);other['market_id']='other';self.assertEqual(fd.normalize([m,other],GAME,'PTS',NOW)[0],[])
  q=quote();self.assertEqual(len(mv.normalize_milestones(fixture(quotes=[q,copy.deepcopy(q)]),'AST',NOW)),1);q2={**q,'sel_id':'other'};self.assertEqual(mv.normalize_milestones(fixture(quotes=[q,q2]),'AST',NOW),[])

class MetadataHttpTests(unittest.TestCase):
 def test_private_readonly_route_validates_scope_and_delegates_existing_handlers(self):
  from coverage_http import attach_coverage
  from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
  import threading,urllib.request,urllib.error
  class Base(BaseHTTPRequestHandler):
   def send_json(self,v,code=200):
    raw=json.dumps(v).encode();self.send_response(code);self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
   def do_GET(self):self.send_json({'old':True})
   def log_message(self,*args):pass
  server=ThreadingHTTPServer(('127.0.0.1',0),attach_coverage(Base));threading.Thread(target=server.serve_forever,daemon=True).start()
  try:
   base='http://127.0.0.1:'+str(server.server_port)
   with patch('coverage_http.coverage_report',return_value={'test':True}) as read:
    with urllib.request.urlopen(base+'/api/market-coverage?game=0022600106&book=bet365') as r:self.assertTrue(json.load(r)['test'])
    read.assert_called_once_with('0022600106','bet365')
   for path,headers,code in [('/api/market-coverage?game=bad&book=bet365',{},400),('/api/market-coverage?game=0022600106&book=bet365',{'Host':'evil.invalid'},403)]:
    with self.assertRaises(urllib.error.HTTPError) as e:urllib.request.urlopen(urllib.request.Request(base+path,headers=headers))
    self.assertEqual(e.exception.code,code);e.exception.close()
   with urllib.request.urlopen(base+'/old') as r:self.assertTrue(json.load(r)['old'])
  finally:server.shutdown();server.server_close()
