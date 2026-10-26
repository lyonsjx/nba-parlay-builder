import unittest
from tools.repository_guard import inspect
from tools.github_release import verify,version_record,REPOSITORY
class RepositorySafetyTests(unittest.TestCase):
 def test_private_data_and_templates(self):
  for path in ('data/bets.sqlite3','cookies.json','.env','config.env','id.key','state.db-wal','backups/history.json','notes.log','foo/pretend.txt'):
   raw=b'SQLite format 3\0' if path.endswith('.txt') else b'ordinary content'
   self.assertTrue(inspect(path,raw),path)
  self.assertEqual(inspect('.env.example',b'API_KEY=replace-me'),[])
 def test_provider_credentials_are_detected_without_printing_values(self):
  value=('fw_'+'a'*48).encode();issues=inspect('source.py',value)
  self.assertEqual(len(issues),1);self.assertNotIn(value.decode(),str(issues));self.assertEqual(issues[0]['file'],'source.py')
 def test_private_repository_and_exact_successful_commit_required(self):
  repo={'full_name':REPOSITORY,'html_url':'https://github.com/'+REPOSITORY,'private':True,'has_pages':False};commit='a'*40;run={'headSha':commit,'status':'completed','conclusion':'success','url':'https://github.com/'+REPOSITORY+'/actions/runs/1'};remote='https://github.com/'+REPOSITORY+'.git'
  self.assertTrue(verify(repo,commit,[run],remote)['private'])
  for bad,sha,runs,url in [({**repo,'private':False},commit,[run],remote),({**repo,'has_pages':True},commit,[run],remote),(repo,'b'*40,[run],remote),(repo,commit,[{**run,'conclusion':'failure'}],remote),(repo,commit,[run],'https://example.com/wrong.git')]:
   with self.assertRaises(RuntimeError):verify(bad,sha,runs,url)

 def test_production_version_includes_recorded_timestamp_without_writes(self):
  installed={'releaseId':'r-test','commit':'a'*40,'createdAt':'2026-10-26T00:00:00+00:00','completedAt':'2026-10-26T00:01:00+00:00'}
  version={'complete':True,'installed':{'releaseId':'r-test','sourceMatches':True},'frontend':{'assetRevision':'assets'},'backend':{'sourceHash':'backend'}}
  result=version_record(version,installed);self.assertEqual(result['deployedAt'],installed['completedAt']);self.assertTrue(result['readOnly'])
  with self.assertRaises(RuntimeError):version_record({**version,'complete':False},installed)
