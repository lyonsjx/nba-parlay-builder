import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from bet_accounting import cents, financial_record, summarize
from betlog import BetStore, grade_ticket
from test_betlog import draft, final_game, GAME, NOW


def ticket(status='won', returned=200, manual=False, **changes):
    t={'id':'one','stake':25,'currency':'CAD','book':'fanduel','legs':[],
       'settlement':{'status':status,'returned':returned,'profit':returned-25 if returned is not None else None,
                     'manual':manual,'settledAt':'2026-10-20T00:00:00Z'}}
    t.update(changes)
    return t


class AccountingTests(unittest.TestCase):
    def test_automatic_win_and_loss_are_not_cash_confirmation(self):
        for t in [ticket(),ticket('lost',0)]:
            a=financial_record(t)
            self.assertFalse(a['confirmed']);self.assertIsNone(a['actualReturnedCents'])
            self.assertIsNotNone(a['comparisonReturnedCents'])
        s=summarize([ticket(),ticket('lost',0)])
        self.assertEqual(s['comparisonNetCents'],15000);self.assertIsNone(s['netCents'])

    def test_cash_identity_and_roi_same_settled_cohort(self):
        s=summarize([ticket(manual=True),ticket('lost',0,True,id='two')])
        self.assertEqual((s['totalCashStakedCents'],s['grossReturnedCents'],s['netCents'],s['roi']),(5000,20000,15000,3))
        self.assertTrue(s['complete'])

    def test_pending_stake_is_not_a_realized_loss(self):
        s=summarize([ticket(manual=True),ticket('pending',None,id='two')])
        self.assertEqual(s['confirmedCashStakeCents'],2500);self.assertEqual(s['pendingWagers'],1)
        self.assertEqual(s['confirmedNetCents'],17500);self.assertIsNone(s['netCents'])

    def test_void_refund_and_cashout_are_distinct(self):
        s=summarize([ticket('void',25,True),ticket('refunded',10,True,id='two'),ticket('cashout',40,True,id='three')])
        self.assertEqual((s['voided'],s['refunded'],s['cashouts']),(1,1,1))
        self.assertEqual(s['grossReturnedCents'],7500);self.assertEqual(s['netCents'],0)
        self.assertEqual((s['wins'],s['losses']),(0,0))

    def test_invalid_or_future_settlements_stay_unconfirmed(self):
        variants=[ticket('lost',3,True),ticket('void',20,True),ticket('refunded',30,True),ticket('won',0,True)]
        for field,value in [('settledAt','2999-01-01T00:00:00Z'),('settledAt','2026-01-01'),('cashConfirmed',False),('returned',25.001),('returned',None)]:
            t=ticket(manual=True);t['settlement'][field]=value;variants.append(t)
        for t in variants:
            with self.subTest(t=t):self.assertFalse(financial_record(t)['confirmed'])

    def test_free_bet_does_not_create_cash_stake_or_cash_roi(self):
        t=ticket('won',500,True,funding='bonus',stake=5)
        s=summarize([t]);self.assertEqual(s['totalCashStakedCents'],0)
        self.assertEqual(s['netCents'],50000);self.assertIsNone(s['roi'])
        self.assertEqual(s['confirmedBonusReturnedCents'],50000)
        s=summarize([t,ticket('lost',0,True,id='cash')]);self.assertEqual(s['netCents'],47500)
        self.assertEqual(s['roi'],19) # Total net / actual cash outlay includes cash bonus winnings.
        self.assertEqual(s['confirmedCashWagerRoi'],-1)

    def test_research_hypothetical_and_archived_are_disclosed(self):
        s=summarize([ticket(archived=True),ticket(researchOnly=True),ticket(hypothetical=True),ticket(predictedAt=NOW)])
        self.assertEqual((s['tickets'],s['archivedExcluded'],s['researchExcluded']),(0,1,3))
        self.assertFalse(s['complete'])

    def test_exact_cents_and_unknown_data(self):
        for v in [True,False,None,-1,float('nan'),float('inf'),'NaN',1.001]:self.assertIsNone(cents(v))
        self.assertEqual(cents(28.48),2848)
        for changes in [{'stake':None},{'funding':'unknown'},{'currency':'USD'}]:
            s=summarize([ticket(manual=True,**changes)]);self.assertEqual(s['invalidTickets'],1);self.assertIsNone(s['netCents'])

    def test_stored_profit_is_recomputed_without_mutation(self):
        t=ticket(manual=True);t['settlement']['profit']=9999;before=copy.deepcopy(t)
        a=financial_record(t);self.assertEqual(a['actualNetCents'],17500);self.assertTrue(any('disagrees' in w for w in a['warnings']));self.assertEqual(t,before)

    def test_legacy_sportsbook_is_resolved_only_from_consistent_legs(self):
        t=ticket();t.pop('book');t['legs']=[{'book':'fanduel'}]
        self.assertEqual(financial_record(t)['book'],'fanduel')
        t['legs'].append({'book':'bet365'});self.assertIsNone(financial_record(t)['book'])

    def test_original_grading_functions_preserved(self):
        import ast
        root=Path(__file__).resolve().parents[1]
        audit=json.loads((root/'docs/betlog-financial-source-hashes.json').read_text())
        raw=(root/'betlog.py').read_text();tree=ast.parse(raw)
        for n in tree.body:
            if isinstance(n,(ast.FunctionDef,ast.ClassDef)):
                if n.name in audit['preservedGrading']:
                    body=ast.get_source_segment(raw,n)
                    self.assertEqual(hashlib.sha256(body.encode()).hexdigest(),audit['preservedGrading'][n.name])

    def test_reported_33_wager_numbers_are_net_not_gross(self):
        stakes=[20,28.48,25.68,29.5]+[25]*28
        rows=[ticket('lost',0,id=str(i),stake=stake) for i,stake in enumerate(stakes)]
        for i,payout in [(4,780),(5,276.88),(6,570.68)]:
            rows[i]['settlement'].update(status='won',returned=payout,profit=payout-25,manual=i==4)
        rows.append(ticket('lost',0,id='bonus',funding='bonus',stake=5))
        s=summarize(rows)
        self.assertEqual((s['tickets'],s['wins'],s['losses']),(33,3,30))
        self.assertEqual((s['totalCashStakedCents'],s['comparisonReturnedCents'],s['comparisonNetCents']),(80366,162756,82390))
        self.assertEqual((s['confirmedTickets'],s['confirmedNetCents'],s['unconfirmedTickets']),(1,75500,32))
        self.assertIsNone(s['netCents']);self.assertIsNone(s['roi'])


class SettlementAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.store=BetStore(Path(self.tmp.name)/'bets.sqlite3');self.t=self.store.create(draft())
    def tearDown(self):self.tmp.cleanup()

    def test_correction_retains_original_payload_and_previous_results(self):
        with self.store.connect() as db:before=db.execute('select payload,created_at,request_id from bets').fetchone();before=tuple(before)
        self.store.save_result(self.t['id'],grade_ticket(self.t,{GAME:final_game()},NOW))
        self.store.settle_manually(self.t['id'],{'status':'won','returned':135,'confirmed':True,'note':'Book receipt ABC'})
        self.store.settle_manually(self.t['id'],{'status':'cashout','returned':90,'confirmed':True,'note':'Correction'})
        b=self.store.list()[0];self.assertEqual(b['accounting']['actualNetCents'],7000)
        self.assertEqual(b['settlement']['cashRevision'],2)
        with self.store.connect() as db:
            self.assertEqual(tuple(db.execute('select payload,created_at,request_id from bets').fetchone()),before)
            events=[json.loads(r[0]) for r in db.execute("select details from bet_events where kind='manual_settlement' order by id")]
        self.assertEqual(events[1]['previousSettlement']['returned'],135)
        self.assertEqual(events[0]['previousSettlement']['manual'],False)
        self.store.save_result(self.t['id'],grade_ticket(self.t,{GAME:final_game()},NOW))
        self.assertEqual(self.store.list()[0]['settlement']['status'],'cashout')

    def test_resume_auto_removes_cash_confirmation(self):
        self.store.settle_manually(self.t['id'],{'status':'lost','confirmed':True,'returned':0})
        self.assertTrue(self.store.list()[0]['accounting']['confirmed'])
        self.store.settle_manually(self.t['id'],{'status':'auto'})
        self.assertFalse(self.store.list()[0]['accounting']['confirmed'])

    def test_explicit_unchecked_or_invalid_adjustment_cannot_save(self):
        for data in [{'status':'won','returned':135,'confirmed':False},{'status':'won','returned':135.001},
                     {'status':'refunded','returned':21},{'status':'lost','returned':10},{'status':'void','returned':0},
                     {'status':'cashout','returned':-1},{'status':'cashout','returned':None}]:
            with self.subTest(data=data),self.assertRaises(ValueError):self.store.settle_manually(self.t['id'],data)
        with self.store.connect() as db:self.assertEqual(db.execute('select count(*) from bet_events').fetchone()[0],1)

    def test_secondary_reports_share_confirmed_cents_not_stored_profit(self):
        from model_health_pricing import sportsbook_report
        from shadow_evaluation import evaluate
        from shadow_forecasts import ShadowStore
        self.store.settle_manually(self.t['id'],{'status':'cashout','returned':30,'confirmed':True})
        with self.store.connect() as db:
            raw=json.loads(db.execute('select settlement from bets').fetchone()[0]);raw['profit']=99999
            db.execute('update bets set settlement=?',(json.dumps(raw),))
        base=Path(self.tmp.name);shadow=ShadowStore(base/'shadow.sqlite3')
        result=sportsbook_report(base/'missing-compat.sqlite3',self.store.path,shadow.path,datetime.now(timezone.utc),root=base,records=[])
        self.assertEqual(result['journal']['confirmedReturned'],30);self.assertEqual(result['journal']['confirmedProfit'],10)
        report=evaluate(shadow,self.store)
        self.assertEqual(report['journal']['returned'],30);self.assertEqual(report['journal']['profit'],10)
        self.assertEqual(report['journal']['confirmedCashStaked'],20)

    def test_zero_cashout_and_partial_refund(self):
        for status,returned in [('cashout',0),('refunded',10)]:
            self.store.settle_manually(self.t['id'],{'status':status,'returned':returned,'confirmed':True})
            self.assertEqual(self.store.list()[0]['accounting']['actualReturnedCents'],returned*100)


if __name__=='__main__':unittest.main()
