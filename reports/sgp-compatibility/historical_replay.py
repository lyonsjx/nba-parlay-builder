"""Offline full marginal-backtest replay; never writes the production web report."""
from pathlib import Path
import sys,json,hashlib
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from backtest import load_season,walk_forward,select_model,paired_week_bootstrap
out=ROOT/'reports/sgp-compatibility';old=json.loads((ROOT/'reports/backtest-2025-26/results.json').read_text())
logs={s:load_season(s)[0] for s in ['2023-24','2024-25','2025-26']}
def progress(day,counts):
 if day.endswith('-01'):print(day,counts['evaluatedAppearances'],flush=True)
development=walk_forward(logs['2024-25'],logs['2023-24'],progress=progress)
holdout=walk_forward(logs['2025-26'],logs['2024-25'],progress=progress)
selected=select_model(development)
comparisons={f'Live blend vs {b}':paired_week_bootstrap(holdout,'blend_20',b) for b in ('prior_only','current_only','last_10')}
comparisons['Development-selected vs live blend']=paired_week_bootstrap(holdout,selected,'blend_20')
comparisons['Development-selected vs live blend · first 20']=paired_week_bootstrap(holdout,selected,'blend_20',scope='first20')
matched={k:old[k]==v for k,v in {'development':development,'holdout':holdout,'selectedModel':selected,'comparisons':comparisons}.items()}
assert all(matched.values()),matched
before=json.loads((out/'before/manifest.json').read_text());protected=[p for p in before if '/' not in p and p.endswith('.py') and p not in ('parlay_service.py','exact_shadow.py','server.py','duplicate_bets.py') or p.startswith('models/') or p in ['web/parlay-optimizer.mjs','web/candidate-pool.mjs','web/joint-probability.mjs','web/points-math.mjs','web/ticket-goal.mjs','web/ticket-funding.mjs','web/interactive-evidence.mjs']]
changed=[p for p in protected if hashlib.sha256((ROOT/p).read_bytes()).hexdigest()!=before[p]]
assert not changed,changed
result={'exactHistoricalReplay':matched,'protectedSourceFilesUnchanged':len(protected),'holdoutBrier':holdout['overall']['blend_20']['brier'],'developmentForecasts':development['overall']['blend_20']['n'],'holdoutForecasts':holdout['overall']['blend_20']['n'],'nbaGamesPerSeason':1230,'nbaSeasons':['2023-24','2024-25','2025-26'],'productionParametersChanged':False,'historicalArchivesWritten':False,'frozenDependencyRegression':'Full test suite plus byte-identical source/artifacts; full joint experiment was not refitted or rerun.'}
(out/'historical-replay.json').write_text(json.dumps(result,indent=2)+'\n');print(result)
