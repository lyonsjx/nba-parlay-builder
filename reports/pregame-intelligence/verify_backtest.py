"""Full unchanged individual walk-forward replay, in an isolated local tree."""
from pathlib import Path
import json,tempfile,subprocess,shutil,hashlib,sys
root=Path.cwd();before={n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in ('backtest.py','recommendations.py','analytics.py','web/backtest.html')}
expected=json.loads((root/'reports/backtest-2025-26/results.json').read_text())
with tempfile.TemporaryDirectory(prefix='courtside-pregame-backtest-') as f:
 p=Path(f);(p/'data/backtests').mkdir(parents=True);(p/'web').mkdir()
 for n in ('backtest.py','recommendations.py','analytics.py','points.py'):shutil.copy2(root/n,p/n)
 for source in (root/'data/backtests').glob('nba_*_Regular_Season.json.gz'):(p/'data/backtests'/source.name).symlink_to(source)
 subprocess.run([sys.executable,str(p/'backtest.py'),'--output',str(p/'output')],cwd=p,check=True)
 replay=json.loads((p/'output/results.json').read_text())
 keys=('codeHashes','settings','selectedModel','development','holdout','comparisons')
 for key in keys:assert replay[key]==expected[key],key
assert all(hashlib.sha256((root/n).read_bytes()).hexdigest()==h for n,h in before.items())
result={'status':'PASS','machine':'Black-Box','isolated':True,'exactMatches':list(keys),'holdoutBrier':replay['holdout']['overall']['blend_20']['brier'],'historicalArtifactsUnchanged':True,'sourceHashes':before}
(root/'reports/pregame-intelligence/backtest-verification.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
