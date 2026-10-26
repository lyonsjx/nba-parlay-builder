"""Exercise the real GET handler without starting collectors or importing server."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest
from urllib.parse import urlsplit,parse_qs

class BootstrapTests(unittest.TestCase):
 def test_bootstrap_matches_directory_metadata_without_shipping_players(self):
  source=Path(__file__).resolve().parents[1]/'server.py'
  handler=next(n for n in ast.parse(source.read_text()).body if isinstance(n,ast.ClassDef) and n.name=='Handler')
  namespace={'AppAssetHandler':object,'urlsplit':urlsplit,'parse_qs':parse_qs,
   'TEAM_LIST':[{'id':1,'full_name':'Fixture team'}],'PLAYER_LIST':[{'id':2,'full_name':'Fixture player'}],
   'PROP_CATEGORIES':{'PTS':{'label':'Points'}},'BOOKS':{'fanduel':{'source':'legacy','name':'FanDuel'}},
   'fanduel_source':lambda:'fixture current provider','categories_for_book':lambda _: {'PTS':{'label':'Points'}},'current_season':lambda:'2026-27'}
  exec(compile(ast.Module(body=[handler],type_ignores=[]),str(source),'exec'),namespace)
  def read(path):return namespace['Handler'].do_GET(SimpleNamespace(path=path,send_json=lambda data,status=200:(status,data)))
  status,directory=read('/api/players');self.assertEqual(status,200)
  status,bootstrap=read('/api/bootstrap');self.assertEqual(status,200)
  self.assertNotIn('players',bootstrap);self.assertEqual(bootstrap,{k:v for k,v in directory.items() if k!='players'})
  self.assertEqual(bootstrap['sportsbooks'][0]['source'],'fixture current provider')

if __name__=='__main__':unittest.main()
