"""Full old-backtest replay and every contextual Bayesian contract cross-check."""
from pathlib import Path
import sys,json,hashlib
import numpy as np
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from backtest import load_season,walk_forward,select_model,paired_week_bootstrap
from contextual_data import METRICS
OUT=Path(__file__).parent
old=json.loads((ROOT/'reports/backtest-2025-26/results.json').read_text())
logs={s:load_season(s)[0] for s in ('2023-24','2024-25','2025-26')}
contract_matches={}
def replay(season,prior):
    arrays={}
    for metric in METRICS:
        with np.load(ROOT/'reports/contextual-milestones/data'/f'{season}-{metric}.npz') as d:arrays[metric]={k:d[k] for k in d.files}
    indices={m:0 for m in METRICS}
    def observe(r):
        m=r['metric']
        if m not in arrays:return
        i=indices[m];d=arrays[m]
        assert (r['player'],r['gameId'],r['date'],r['target'])==(d['player'][i],d['game'][i],d['date'][i],d['target'][i])
        assert r['probabilities']['blend_20']==d['p'][i],(season,m,i)
        assert r['outcome']==d['y'][i]
        indices[m]+=1
    result=walk_forward(logs[season],logs[prior],observer=observe)
    for m,d in arrays.items():assert indices[m]==len(d['p'])
    contract_matches[season]=indices;print(season,indices,flush=True)
    return result

development=replay('2024-25','2023-24');holdout=replay('2025-26','2024-25');selected=select_model(development)
comparisons={f'Live blend vs {b}':paired_week_bootstrap(holdout,'blend_20',b) for b in ('prior_only','current_only','last_10')}
comparisons['Development-selected vs live blend']=paired_week_bootstrap(holdout,selected,'blend_20')
comparisons['Development-selected vs live blend · first 20']=paired_week_bootstrap(holdout,selected,'blend_20',scope='first20')
matched={k:old[k]==v for k,v in {'development':development,'holdout':holdout,'selectedModel':selected,'comparisons':comparisons}.items()};assert all(matched.values()),matched
before=json.loads((OUT/'before/manifest.json').read_text());changed=[p for p,h in before.items() if p not in ['README.md','server.py','web/index.html','web/sgp-feedback.js','web/parlay-lab.js','web/exact-lab.css','tests/test_model_health.py'] and hashlib.sha256((ROOT/p).read_bytes()).hexdigest()!=h];assert not changed,changed
result={'exactHistoricalReplay':matched,'contextualContractBaselineAndOutcomeMatches':contract_matches,
        'protectedExistingFilesUnchanged':len(before)-7,'allowedChanges':['README.md','server.py','web/index.html','web/sgp-feedback.js','web/parlay-lab.js','web/exact-lab.css','tests/test_model_health.py'],'changedExistingFiles':changed,
        'baselineHoldoutBrier':holdout['overall']['blend_20']['brier'],'productionOptimizerMathChanged':False,'manualQuoteWorkflowChanged':True,'shadowChanged':False,'deployment':False}
(OUT/'historical-replay.json').write_text(json.dumps(result,indent=2)+'\n');print(result)
