from datetime import datetime,timedelta,timezone
import json
from pathlib import Path
import sqlite3
from contextlib import closing
from tempfile import TemporaryDirectory
import unittest

from forecast_log import ForecastStore

NOW=datetime(2026,10,22,18,tzinfo=timezone.utc)


def selection(**changes):
    return {'book':'bet365','gameId':'0022600007','gameLabel':'DEN @ OKC','playerId':'1630559',
            'name':'Player','team':'OKC','metric':'AST','threshold':3,'american':163,'decimal':2.625,
            'breakEven':100/2.625,'startsAt':'2026-10-23T01:30:00Z','gameStatus':1,
            'checkedAt':NOW.isoformat(),'recommendation':{'version':'season-blend-v1','status':'ready',
                'eligible':True,'asOfDate':'2026-10-22','estimatedHit':75,'current':{'hits':1,'n':1},
                'prior':{'hits':60,'n':80},'priorGames':20,'roleChanged':False},**changes}


class ForecastLogTests(unittest.TestCase):
    def test_repeated_quotes_deduplicate_and_new_prices_never_replace_old_snapshots(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/'forecasts.sqlite3';store=ForecastStore(path)
            row=selection()
            self.assertEqual(store.record([row],NOW),1)
            self.assertEqual(store.record([row],NOW+timedelta(seconds=10)),0)
            self.assertEqual(store.record([selection(decimal=2.5,american=150)],NOW+timedelta(seconds=20)),1)
            with closing(sqlite3.connect(path)) as connection:
                data=connection.execute('SELECT decimal,probability,recorded_at,snapshot_json FROM forecasts ORDER BY recorded_at').fetchall()
            self.assertEqual([r[0] for r in data],[2.625,2.5])
            self.assertEqual(data[0][1],.75)
            self.assertEqual(data[0][2],NOW.isoformat())
            snapshot=json.loads(data[0][3])
            self.assertEqual(snapshot['recommendation']['priorGames'],20)
            self.assertEqual(snapshot['checkedAt'],row['checkedAt'])
            self.assertEqual(len(snapshot['modelCodeSha256']),64)

    def test_invalid_stale_unavailable_and_started_cases_are_not_pregame_evidence(self):
        row=selection();model=row['recommendation']
        invalid=[selection(priceStale=True),selection(offerUnavailable=True),selection(gameStatus=2),
                 selection(startsAt='2026-10-22T17:00:00Z'),selection(checkedAt='2026-10-22T16:00:00Z'),
                 selection(playerId='unmatched'),selection(recommendation={**model,'eligible':False}),
                 selection(recommendation={**model,'status':'stale'}),
                 selection(recommendation={**model,'asOfDate':'2026-10-21'}),selection(decimal=0)]
        with TemporaryDirectory() as folder:
            path=Path(folder)/'forecasts.sqlite3'
            self.assertEqual(ForecastStore(path).record(invalid,NOW),0)
            self.assertFalse(path.exists())

    def test_records_remain_isolated_between_books_and_model_revisions(self):
        row=selection();model=row['recommendation']
        with TemporaryDirectory() as folder:
            path=Path(folder)/'forecasts.sqlite3';store=ForecastStore(path)
            self.assertEqual(store.record([row,selection(book='fanduel'),selection(recommendation={**model,'version':'future-version'})],NOW),3)
            with closing(sqlite3.connect(path)) as connection:
                data=connection.execute('SELECT book,model_version FROM forecasts').fetchall()
            self.assertEqual(len(data),3)
            self.assertEqual(len(set(data)),3)


if __name__=='__main__':unittest.main()
