import importlib.util,json,tempfile,unittest
from pathlib import Path
from betlog import BetStore,ticket_snapshot,grade_ticket
from parlay_service import validate
from test_betlog import draft,final_game,GAME,NOW

class BonusBetTests(unittest.TestCase):
 def test_cash_snapshots_and_old_journal_retries_match_the_recorded_prechange_implementation(self):
  path=Path(__file__).resolve().parents[1]/'reports/free-bet-moonshot/before/betlog.py'
  spec=importlib.util.spec_from_file_location('cash_baseline_betlog',path);old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
  for stake in (2.5,5,20,25):
   for boost in (0,30,70):
    for quote in ('','+775','-125'):
     d=draft(stake=stake,boostPercent=boost,quotedAmerican=quote)
     self.assertEqual(json.dumps(old.ticket_snapshot(d),sort_keys=True),json.dumps(ticket_snapshot(d),sort_keys=True))
  with tempfile.TemporaryDirectory() as f:
   path=Path(f)/'legacy.sqlite3';d=draft();previous=old.BetStore(path).create(d);current=BetStore(path).create({**d,'funding':'cash'})
   self.assertEqual(previous['id'],current['id']);self.assertEqual(previous,{k:v for k,v in current.items() if k!='accounting'})
   self.assertEqual(current['accounting']['version'],'bet-accounting-v1')
 def test_denomination_quote_boost_and_cash_outlay(self):
  for stake in (2.5,5,10,25):
   _,t=ticket_snapshot(draft(stake=stake,boostPercent=0,quotedAmerican='+10000',funding='bonus'))
   self.assertEqual(t['potentialReturn'],stake*100);self.assertEqual(t['cashOutlay'],0)
  _,t=ticket_snapshot(draft(stake=5,boostPercent=30,quotedAmerican='+10000',funding='bonus'));self.assertEqual(t['potentialReturn'],650)
  _,t=ticket_snapshot(draft(stake=5,boostPercent=0,quotedAmerican='+10000',funding='bonus',bonusStakeReturned=True));self.assertEqual(t['potentialReturn'],505)
 def test_legacy_cash_snapshot_and_retry_are_byte_identical(self):
  d=draft();_,old=ticket_snapshot(d);_,explicit=ticket_snapshot({**d,'funding':'cash','bonusStakeReturned':False});self.assertEqual(old,explicit);self.assertNotIn('funding',old)
  with tempfile.TemporaryDirectory() as f:
   store=BetStore(Path(f)/'bets.sqlite3');a=store.create(d);b=store.create({**d,'funding':'cash'});self.assertEqual(a['id'],b['id'])
 def test_auto_settlement_tracks_cash_profit_and_no_cash_loss(self):
  _,t=ticket_snapshot(draft(stake=5,boostPercent=0,quotedAmerican='+10000',funding='bonus'))
  win=grade_ticket(t,{GAME:final_game()},NOW);self.assertEqual(win['returned'],500);self.assertEqual(win['profit'],500)
  loss=grade_ticket(t,{GAME:final_game(points=0)},NOW);self.assertEqual(loss['returned'],0);self.assertEqual(loss['profit'],0)
 def test_bonus_logging_manual_settlement_and_void_preserve_zero_cash_cost(self):
  with tempfile.TemporaryDirectory() as f:
   store=BetStore(Path(f)/'bets.sqlite3');t=store.create(draft(stake=5,boostPercent=0,quotedAmerican='+10000',funding='bonus'))
   self.assertEqual(t['funding'],'bonus')
   for status,returned,expected in [('lost',None,0),('void',None,0),('won',500,500)]:
    store.settle_manually(t['id'],{'status':status,'returned':returned});r=store.list()[0]['settlement'];self.assertEqual(r['profit'],expected);self.assertEqual(r['returned'],expected)
 def test_invalid_funding_terms_rejected_and_api_moonshot_amount_is_editable(self):
  for fields in ({'funding':'maybe'},{'bonusStakeReturned':'false'}):
   with self.assertRaises(ValueError):ticket_snapshot(draft(**fields))
  for amount in (2.5,5,10,25):
   c=validate({'gameId':'0022600007','strategy':'moonshot','stake':amount});self.assertEqual(c['stake'],amount);self.assertEqual(c['returnGoal'],500);self.assertEqual(c['minHit'],20);self.assertFalse(c['positiveEdge']);self.assertEqual(c['funding'],'bonus')
  c=validate({'gameId':'0022600007'});self.assertEqual(c['stake'],25);self.assertEqual(c['minHit'],70);self.assertEqual(c['funding'],'cash')
