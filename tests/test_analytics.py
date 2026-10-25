import unittest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from analytics import normalize, select, summarize, analyze


def row(id,date,matchup,pts=20,minutes=30):
    return {'Game_ID':id,'GAME_DATE':date,'MATCHUP':matchup,'WL':'W','MIN':minutes,'PTS':pts,'REB':8,'AST':5,'FG3M':2,'STL':1,'BLK':1,'TOV':2}


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.games=normalize([row('1','Jan 01, 2026','TOR vs. BOS',10),row('2','Jan 03, 2026','TOR @ BOS',20),row('3','Jan 05, 2026','TOR vs. CHI',30)])

    def test_dnp_and_duplicates_excluded_zero_points_kept(self):
        data=[row('1','Jan 01, 2026','TOR vs. BOS',0),row('1','Jan 01, 2026','TOR vs. BOS',0),row('2','Jan 02, 2026','TOR vs. BOS',0,0)]
        actual=normalize(data)
        self.assertEqual(len(actual),1)
        self.assertEqual(actual[0]['PTS'],0)

    def test_games_sorted_and_combos_calculated_per_game(self):
        self.assertEqual([g['id'] for g in self.games],['3','2','1'])
        self.assertEqual(self.games[0]['PRA'],43)
        self.assertEqual(self.games[0]['PR'],38)
        self.assertEqual(self.games[0]['PA'],35)
        self.assertEqual(self.games[0]['RA'],13)

    def test_context_is_filtered_before_window(self):
        subset=select(self.games,venue='home',opponent='BOS',window=1)
        self.assertEqual([g['id'] for g in subset],['1'])

    def test_statistics_and_pushes_use_all_games_as_denominator(self):
        summary=summarize(self.games,'PTS',20)
        self.assertEqual(summary['mean'],20)
        self.assertEqual(summary['median'],20)
        self.assertEqual((summary['over'],summary['under'],summary['push']),(1,1,1))
        self.assertAlmostEqual(summary['overPct'],100/3)
        self.assertEqual(summarize(self.games[:2],'PTS')['median'],25)

    def test_no_games_are_not_zero_averages(self):
        summary=summarize([],'PTS',20)
        self.assertIsNone(summary['mean'])
        self.assertIsNone(summary['averages']['PTS'])
        self.assertIsNone(summary['overPct'])

    def test_comparison_segments_have_explicit_denominators(self):
        analysis=analyze(self.games,venue='home',opponent='BOS',window=5)
        self.assertEqual(analysis['summary']['n'],1)
        segments={s['label']:s for s in analysis['segments']}
        self.assertEqual(segments['Last 5']['n'],1)
        self.assertEqual(segments['Season']['n'],3)
        self.assertEqual(segments['Home']['n'],2)
        self.assertEqual(segments['Away']['n'],1)
        self.assertEqual(segments['vs BOS']['n'],2)

    def test_unknown_or_missing_values_are_not_fabricated(self):
        bad=row('4','Jan 07, 2026','TOR vs. CHI');bad['PTS']=None
        unknown=row('5','Jan 08, 2026','UNKNOWN')
        self.assertEqual(normalize([bad,unknown]),[])

if __name__=='__main__':unittest.main()
