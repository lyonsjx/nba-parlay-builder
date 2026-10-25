import copy,unittest
import test_parlay_service as fixtures
from test_parlay_service import game,board,NOW
from parlay_service import validate,node_optimize

class SGPTests(unittest.TestCase):
    setup=fixtures.DiscoveryTests.setup
    wait=fixtures.DiscoveryTests.wait
    def test_best_tonight_solves_separately_and_ranks_same_size_by_mean(self):
        seen=[]
        def scan(g,m,b):
            v=board(g,m,b);v['rows'][0]['recommendation']['estimatedHit']=80 if g['id']==game(1)['id'] else 90
            return v,{}
        def solve(payload,node):
            seen.append(copy.deepcopy(payload));return node_optimize(payload,node)
        self.setup(scanner=scan,optimizer=solve)
        out=self.wait(self.service.submit({'gameMode':'best-tonight','legCount':3,'returnGoal':50}))
        self.assertEqual(len(seen),2)
        self.assertTrue(all({r['gameId'] for r in p['candidates']}=={p['gameId']} for p in seen))
        self.assertEqual(out['result']['primary']['legs'][0]['gameId'],game(2)['id'])
        for e in out['gameResults']:
            t=e['result']['primary'];self.assertEqual(len(t['legs']),3)
            self.assertEqual({l['gameId'] for l in t['legs']},{e['gameId']})
            self.assertEqual(self.service.verify(out['id'],t['id'])['settings']['gameId'],e['gameId'])
    def test_best_tonight_locks_restrict_discovery_and_are_not_replaced(self):
        lock=board(game(2),'PTS')['rows'][0]
        self.setup();out=self.wait(self.service.submit({'gameMode':'best-tonight','lockedLegs':[lock],'legCount':3,'returnGoal':50}))
        self.assertEqual({v[0] for v in self.calls},{game(2)['id']})
        self.assertIn(lock['id'],[l['id'] for l in out['result']['primary']['legs']])
        for settings in [{'gameMode':'multi-game'},{'gameMode':'best-tonight','lockedLegs':[lock,board(game(1),'AST')['rows'][0]]},{'gameMode':'best-tonight','lockedLegs':[lock,lock]}]:
            with self.assertRaises(ValueError):validate(settings)
    def test_discovery_loads_all_four_even_when_candidate_filter_selects_one_stat(self):
        self.setup();out=self.wait(self.service.submit({'gameId':game(1)['id'],'metrics':['PTS'],'legCount':1,'returnGoal':40}))
        self.assertEqual({v[1] for v in self.calls},{'PTS','REB','AST','FG3M'})
        self.assertEqual({l['metric'] for l in out['result']['primary']['legs']},{'PTS'})
        self.assertEqual(len(out['gameResults'][0]['result']['diagnostics']['categories']),4)
    def test_both_teams_are_eligible_and_third_team_is_identity_excluded(self):
        def scan(g,m,b):
            v=board(g,m,b);a=v['rows'][0];away={**a,'id':a['id']+'b','playerId':'102','team':'OKC'};foreign={**a,'id':a['id']+'c','playerId':'103','team':'BOS'}
            v['rows']=[a,away,foreign];return v,{}
        self.setup(scanner=scan);out=self.wait(self.service.submit({'gameId':game(1)['id'],'legCount':6,'returnGoal':200}))
        self.assertEqual({l['team'] for l in out['result']['primary']['legs']},{'DEN','OKC'})
        self.assertEqual(out['result']['diagnostics']['upstreamIdentityExclusions'],4)
    def test_malformed_optimizer_output_is_rejected_before_capture_or_copy(self):
        for kind in ['game','book','price','count','lock']:
            captures=[]
            def bad(p,n):
                r=node_optimize(p,n);t=r['primary']
                if kind=='game':t['legs'][0]['gameId']=game(2)['id']
                if kind=='book':t['legs'][0]['book']='bet365'
                if kind=='price':t['legs'][0]['american']=9000
                if kind=='count':t['legs'].pop()
                if kind=='lock':t['legs'][0]['metric']='FG3M'
                return r
            self.setup(optimizer=bad,on_ready=captures.append);out=self.wait(self.service.submit({'gameId':game(1)['id'],'legCount':3,'returnGoal':50}))
            self.assertEqual(out['status'],'error',kind);self.assertEqual(captures,[])
    def test_empty_slate_is_unknown_with_no_provider_calls(self):
        self.setup();self.schedule['games']=[]
        out=self.wait(self.service.submit({'gameMode':'best-tonight'}))
        self.assertEqual(out['result']['status'],'no-games');self.assertEqual(out['result']['search']['certification'],'unknown');self.assertEqual(self.calls,[])
    def test_sparse_games_cannot_be_combined_into_a_six_leg_ticket(self):
        self.setup();out=self.wait(self.service.submit({'gameMode':'best-tonight','legCount':6}))
        self.assertIsNone(out['result']['primary']);self.assertTrue(out['result']['search']['provenInfeasible'])
        self.assertEqual(len(out['gameResults']),2)
    def test_partial_coverage_in_another_game_prevents_tonight_proof(self):
        def scan(g,m,b):
            if g['id']==game(2)['id'] and m=='AST':raise RuntimeError('Provider outage')
            return board(g,m,b),{}
        self.setup(scanner=scan);out=self.wait(self.service.submit({'gameMode':'best-tonight','legCount':3,'returnGoal':50}))
        self.assertIsNotNone(out['result']['primary']);self.assertFalse(out['result']['search']['provenOptimal']);self.assertFalse(out['coverageComplete'])
    def test_explicit_cap_cannot_prove_global_infeasibility(self):
        self.setup();out=self.wait(self.service.submit({'gameMode':'best-tonight','legCount':3,'returnGoal':50,'poolLimit':1}))
        self.assertIsNone(out['result']['primary']);self.assertFalse(out['result']['search']['provenInfeasible']);self.assertEqual(out['result']['search']['certification'],'unknown');self.assertTrue(out['result']['search']['approximate'])

    def test_different_tipoff_times_exclude_only_games_past_tipoff(self):
        games=[game(1),{**game(2),'startsAt':'2026-10-23T15:00:00Z'}]
        self.setup(games=games);out=self.wait(self.service.submit({'gameMode':'best-tonight','legCount':3,'returnGoal':50}))
        self.assertEqual({v[0] for v in self.calls},{game(1)['id']});self.assertEqual(len(out['gameResults']),1)
