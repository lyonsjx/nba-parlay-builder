import hashlib, json, sqlite3, tempfile, unittest
from pathlib import Path
from quality_audit import arithmetic, readonly, sha
from recommendations import posterior_parameters
from replay_core import assert_generation_input, validate_case

class QualityAuditTests(unittest.TestCase):
    def test_posterior_sufficient_statistics_and_changed_role(self):
        for changed in (False,True):
            a,b,s=posterior_parameters(1,2,40,60,changed)
            rec={'current':{'n':2,'hits':1},'prior':{'n':60,'hits':40},'roleChanged':changed,'estimatedHit':100*a/(a+b),'priorGames':s,'effectiveGames':s+2}
            self.assertEqual(arithmetic([{'id':'test','recommendation':rec}])['failures'],[])
            rec['estimatedHit']+=.01
            self.assertEqual(arithmetic([{'id':'test','recommendation':rec}])['failures'],['test'])

    def test_read_only_snapshot_and_outcome_query_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'data.sqlite3'
            with sqlite3.connect(path) as db:
                db.execute('create table runs(id text)');db.execute("insert into runs values ('one')")
                db.execute('create table final_games(id text)');db.execute('create table forecasts(settlement text)')
            before=sha(path)
            with readonly(path) as db:
                self.assertEqual(db.execute('select id from runs').fetchone()[0],'one')
                for sql in ('delete from runs','select * from final_games','select settlement from forecasts'):
                    with self.assertRaises(sqlite3.DatabaseError):db.execute(sql)
            self.assertEqual(sha(path),before)

    def test_generation_rejects_postgame_inputs(self):
        for key in ('settlement','outcome','actual','finalBox','boxScore','final_games','wonLegs','missedLegs'):
            with self.assertRaises(ValueError):assert_generation_input({'rows':[{'nested':{key:1}}]})

    def test_hash_is_streamed_and_stable(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'input';p.write_bytes(b'a'*(1024*1024+1))
            self.assertEqual(sha(p),hashlib.sha256(p.read_bytes()).hexdigest())

if __name__=='__main__':unittest.main()
