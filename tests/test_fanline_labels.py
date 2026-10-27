"""Provider label variants must preserve the complete exact native X+ grid."""
import copy,hashlib,json,os,unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import fanline_feed as f
from test_fanline_feed import market,payload,GAME,NOW,EPOCH

class LabelsTests(unittest.TestCase):
 def test_long_and_short_labels_preserve_all_players_and_thresholds(self):
  cases=[('PTS','TO_SCORE_{n}+_POINTS','To Score {n}+ Points','{n}+ Points',[5,10,15,20,25,30,35,40,45]),('REB','TO_RECORD_{n}+_REBOUNDS','To Record {n}+ Rebounds','{n}+ Rebounds',[2,4,6,8]),('AST','TO_RECORD_{n}+_ASSISTS','To Record {n}+ Assists','{n}+ Assists',[2,4,6,8]),('FG3M','{n}+_MADE_THREES','{n}+ Made Threes','{n}+ Threes',[1,2,3,4,5])]
  for metric,code,long,short,targets in cases:
   with self.subTest(metric=metric):
    markets=[market(code.format(n=n),(long if i%2 else short).format(n=n),market_id=str(100+i),selections=[{'selection_id':str(200+j),'name':'Synthetic '+name,'american':-200,'status':'ACTIVE'} for j,name in enumerate(['Alpha','Beta','Gamma'])]) for i,n in enumerate(targets)]
    before=copy.deepcopy(markets);rows,_,present=f.normalize(markets,GAME,metric,NOW)
    self.assertTrue(present);self.assertEqual(len(rows),3*len(targets));self.assertEqual({r['threshold'] for r in rows},set(targets));self.assertEqual(len({r['name'] for r in rows}),3);self.assertEqual(markets,before)
    coverage=f.coverage_for(markets,GAME,metric,NOW,rows)
    self.assertEqual(coverage['counts']['rawContracts'],len(rows));self.assertEqual(coverage['counts']['parsedContracts'],len(rows))
 def test_short_labels_cannot_change_period_stat_threshold_or_contract(self):
  for label in ['25+ Points','20+ Rebounds','20+ Points in Each Half','First Half 20+ Points','Over 20 Points','20 Points','20+ Points + Rebounds']:
   self.assertEqual(f.normalize([market(name=label)],GAME,'PTS',NOW)[0],[],label)
  for change in [{'period':'1h'},{'category':'game_prop'},{'market_type':'FIRST_HALF_TO_SCORE_20+_POINTS'},{'market_type':'TO_RECORD_20+_REBOUNDS'}]:
   self.assertEqual(f.normalize([market(name='20+ Points',**change)],GAME,'PTS',NOW)[0],[])
  self.assertEqual(f.normalize([market('1+_MADE_THREES','1+ Three Pointers')],GAME,'FG3M',NOW)[0],[])
 def test_short_label_suspensions_and_conflicting_duplicates_still_fail_closed(self):
  m=market(name='20+ Points',status='SUSPENDED');self.assertTrue(f.normalize([m],GAME,'PTS',NOW)[0][0]['offerUnavailable'])
  self.assertEqual(f.normalize([market(name='20+ Points'),market(name='20+ Points',market_id='other')],GAME,'PTS',NOW)[0],[])

class SavedSnapshotTests(unittest.TestCase):
 def setUp(self):
  self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
  for p in [patch.object(f,'CACHE',self.root),patch.dict(os.environ,{'FANLINEWIRE_API_KEY':'synthetic-label-key'}),patch.object(f.time,'time',return_value=EPOCH+2400)]:p.start();self.addCleanup(p.stop)
  self.raw={'data':payload([market(name='20+ Points'),market('TO_SCORE_45+_POINTS','To Score 45+ Points',market_id='734.124')]),'keyId':hashlib.sha256(b'synthetic-label-key').hexdigest()[:16],'fetchedAt':NOW,'fetchedEpoch':EPOCH}
  self.saved={'rows':f.normalize([self.raw['data']['markets'][1]],GAME,'PTS',NOW)[0],'metric':'PTS','fetchedAt':NOW,'cachedAt':EPOCH}
  self.path=self.root/f'{"2026-10-23"}_{GAME["id"]}_PTS.json';f.write(self.path,self.saved);f.write(self.root/'board.json',self.raw)
 def test_outage_reparses_and_persists_grid_without_request_or_age_reset(self):
  before=self.path.read_bytes();raw_before=(self.root/'board.json').read_bytes()
  with patch.object(f,'snapshot',side_effect=f.FeedError('Synthetic outage')),patch.object(f.requests,'get') as network:
   result=f.load_prices(GAME,'2026-10-23');network.assert_not_called()
  self.assertEqual({r['threshold'] for r in result['rows']},{20,45});self.assertEqual(result['fetchedAt'],NOW);self.assertEqual(result['cachedAt'],EPOCH);self.assertTrue(result['stale']);self.assertEqual(result['refreshErrorCode'],'FANLINE_UNAVAILABLE');self.assertTrue(all(r['checkedAt']==NOW for r in result['rows']))
  self.assertEqual((self.root/'board.json').read_bytes(),raw_before)
  self.assertEqual((self.root/'normalization-recovery'/(hashlib.sha256(before).hexdigest()+'.json')).read_bytes(),before)
  persisted=f.read(self.path);self.assertEqual(persisted['rows'],result['rows']);self.assertEqual(persisted['cachedAt'],EPOCH)
 def test_repaired_grid_survives_raw_board_replacement_reload_and_final_game(self):
  with patch.object(f,'snapshot',side_effect=f.FeedError('Synthetic outage')):
   repaired=f.load_prices(GAME,'2026-10-23')
  # The next accepted board has only game markets; all native props disappeared.
  replacement={**self.raw,'data':payload([market(market_type='MONEY_LINE',market_name='Moneyline')])}
  f.write(self.root/'board.json',replacement)
  for game in [GAME,{**GAME,'status':3}]:
   with patch.object(f,'snapshot',return_value=(replacement,{})) as feed:
    again=f.load_prices(game,'2026-10-23')
    if game['status']==3:feed.assert_not_called()
   self.assertEqual(again['rows'],repaired['rows']);self.assertEqual(again['fetchedAt'],NOW);self.assertEqual(again['cachedAt'],EPOCH);self.assertTrue(again['stale'])
 def test_final_game_repairs_old_parser_cache_without_contacting_feed(self):
  with patch.object(f,'snapshot') as feed:
   result=f.load_prices({**GAME,'status':3},'2026-10-23');feed.assert_not_called()
  self.assertEqual(len(result['rows']),2);self.assertTrue(result['stale']);self.assertEqual(f.read(self.path)['rows'],result['rows'])
 def test_recovery_cannot_overwrite_concurrently_published_newer_prices(self):
  repaired=f.reparse_saved_snapshot(GAME,'PTS',self.saved,{})
  newer={**repaired,'fetchedAt':'2026-10-23T20:32:00Z','cachedAt':EPOCH+3600}
  f.write(self.path,newer)
  self.assertEqual(f.store_prices(self.path,repaired,expected=self.saved,preserve=True),newer)
  self.assertEqual(f.read(self.path),newer);self.assertFalse((self.root/'normalization-recovery').exists())
 def test_success_cannot_replace_newer_cache_and_conflicting_same_time_repair_is_not_published(self):
  repaired=f.reparse_saved_snapshot(GAME,'PTS',self.saved,{})
  newer={**repaired,'fetchedAt':'2026-10-23T20:32:00Z','cachedAt':EPOCH+3600};f.write(self.path,newer)
  self.assertEqual(f.store_prices(self.path,repaired),newer)
  current={**repaired,'normalizationVersion':'later-parser'};f.write(self.path,current)
  self.assertEqual(f.store_prices(self.path,repaired,expected=self.saved,preserve=True),current)
 def test_other_key_older_future_wrong_game_and_bad_raw_snapshots_do_not_replace_saved(self):
  for variant in [{**self.raw,'keyId':'other'},{**self.raw,'fetchedAt':'2026-10-23T19:00:00Z'},{**self.raw,'fetchedAt':'2026-10-24T19:32:00Z'},{**self.raw,'data':payload([market(away_team='Boston Celtics')])},{**self.raw,'data':{'ok':False,'state':'nj','markets':[]}},{**self.raw,'data':None},{**self.raw,'data':payload([None])}]:
   with self.subTest(variant=list(variant)):
    f.write(self.root/'board.json',variant);self.assertEqual(f.reparse_saved_snapshot(GAME,'PTS',self.saved,{}),self.saved)
 def test_fallback_can_recover_unparsed_market_but_does_not_rewrite_current_parser_cache(self):
  result=f.reparse_saved_snapshot(GAME,'PTS',None,{});self.assertEqual(len(result['rows']),2)
  current={**self.saved,'normalizationVersion':f.NORMALIZATION_VERSION};self.assertEqual(f.reparse_saved_snapshot(GAME,'PTS',current,{}),current)
 def test_success_publishes_complete_grid_then_outage_keeps_age_and_all_rows(self):
  with patch.object(f,'snapshot',return_value=(self.raw,{})),patch.object(f.time,'time',return_value=EPOCH+60):
   fresh=f.load_prices(GAME,'2026-10-23')
  self.assertEqual(len(fresh['rows']),2);self.assertFalse(fresh.get('stale'));self.assertEqual(fresh['normalizationVersion'],f.NORMALIZATION_VERSION)
  with patch.object(f,'snapshot',side_effect=f.FeedError('Synthetic outage')):
   saved=f.load_prices(GAME,'2026-10-23')
  self.assertTrue(saved['stale']);self.assertEqual(saved['rows'],fresh['rows']);self.assertEqual(saved['fetchedAt'],fresh['fetchedAt']);self.assertEqual(saved['cachedAt'],fresh['cachedAt'])
