"""Credential-free portable checks; private historical suites stay on Black-Box."""
from pathlib import Path
import argparse,ast,concurrent.futures,json,os,re,subprocess,sys,unittest
ROOT=Path(__file__).resolve().parents[1]

def static():
 files=subprocess.check_output(['git','ls-files','-z'],cwd=ROOT).decode().rstrip('\0').split('\0')
 for rel in files:
  if rel.endswith('.py'):ast.parse((ROOT/rel).read_text(),filename=rel)
 def js(rel):subprocess.run(['node','--check',str(ROOT/rel)],check=True,capture_output=True)
 scripts=[p for p in files if p.endswith(('.js','.mjs','.cjs'))]
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(js,scripts))
 print(json.dumps({'pythonSyntax':'passed','javascriptSyntaxFiles':len(scripts)}))

def test():
 # Clear real provider configuration before any test module can import the app.
 for key in list(os.environ):
  if key.endswith('_API_KEY') or key.startswith('COURTSIDE_') and key.endswith('_DB'):os.environ.pop(key,None)
 os.environ['NBA_ODDS_ENV_PATH']=str(ROOT/'.ci-no-provider-credentials.env')
 sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
 manifest=json.loads((ROOT/'tests/ci-suite.json').read_text());discovered={p.stem for p in (ROOT/'tests').glob('test_*.py')}
 classified=set(manifest['portable'])|set(manifest['localFullSuite'])
 if discovered!=classified or set(manifest['portable'])&set(manifest['localFullSuite']):raise RuntimeError('Every Python test module needs an explicit CI classification')
 loader=unittest.TestLoader();loaded=unittest.TestSuite(loader.loadTestsFromName(m) for m in manifest['portable'])
 def flatten(s):
  for item in s:
   if isinstance(item,unittest.TestSuite):yield from flatten(item)
   else:yield item
 cases=list(flatten(loaded));local=set(manifest.get('localArtifactCases',{}))
 if not local.issubset({c.id() for c in cases}):raise RuntimeError('Unknown local artifact test ID')
 suite=unittest.TestSuite(c for c in cases if c.id() not in local)
 result=unittest.TextTestRunner(verbosity=1).run(suite)
 print(json.dumps({'portableModules':len(manifest['portable']),'testsRun':result.testsRun,'localArtifactCases':manifest.get('localArtifactCases',{}),'localOnlyModules':manifest['localFullSuite'],'localSuiteCommand':'python tools/courtside_release.py test'}))
 return 0 if result.wasSuccessful() else 1

def javascript():
 manifest=json.loads((ROOT/'tests/ci-suite.json').read_text());local=manifest['localArtifactJavaScriptCases']
 print(json.dumps({'explicitLocalArtifactCases':local,'completeSuiteRemainsRequiredOnBlackBox':True}),flush=True)
 pattern='^(?:'+'|'.join(re.escape(name) for name in local)+')$'
 return subprocess.run(['node','--test','--test-skip-pattern',pattern,*map(str,sorted((ROOT/'tests').glob('test_*.mjs')))],cwd=ROOT).returncode

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['static','test','javascript']);a=p.parse_args();sys.exit(test() if a.command=='test' else javascript() if a.command=='javascript' else static())
