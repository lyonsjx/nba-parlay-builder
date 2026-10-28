"""Score a frozen broad-minutes model on an explicitly reused historical season."""
from datetime import datetime, timezone
from pathlib import Path
import argparse
import json
import numpy as np
from joint_evaluation import score, paired_interval
from minutes_support import load, build, probabilities
from minutes_challenger import MinutesChallenger
from probability_repair import ROOT, write
from probability_repair_data import archives, digest


def evaluate(experiment, output):
    model,freeze=load(experiment);logs,inventory=archives(ROOT)
    data,excluded=build(logs['2025-26'],logs['2024-25']);q=probabilities(model,data['X']);p=data['p'];y=data['y']
    old=MinutesChallenger();v1=old.model
    old_p=1/(1+np.exp(-np.clip((data['X'][:,:len(v1['features'])]-v1['means'])/v1['scales']@np.array(v1['coefficients']),-35,35)))
    representative=data['representative'];groups={}
    masks={'primary':representative,**{k:representative&data[k] for k in ('shortHistory','lowMinutes','shortTeam','early')},
           **{m:representative&(data['metric']==m) for m in ('PTS','REB','AST','FG3M')}}
    for name,mask in masks.items():
        pair=mask&data['v1Supported']
        groups[name]={'candidate':score(q[mask],y[mask]),'production':score(p[mask],y[mask]),
                      'v1SupportedIntersection':{'candidate':score(q[pair],y[pair]),'v1':score(old_p[pair],y[pair]),'production':score(p[pair],y[pair])}}
    # Nested milestones must remain ordered on every same-player/game/stat group.
    same=(data['player'][1:]==data['player'][:-1])&(data['game'][1:]==data['game'][:-1])&(data['metric'][1:]==data['metric'][:-1])
    violations=int(np.sum(same&(q[1:]>q[:-1]+1e-12)))
    if violations:raise ValueError('nonmonotone_predictions')
    result={'at':datetime.now(timezone.utc).isoformat(),'artifactSha256':freeze['artifactSha256'],
            'codeSha256':digest(Path(__file__)),'inventory':inventory['2025-26'],'excludedMetricAppearances':excluded,
            'historicalStatus':'REUSED_DEVELOPMENT_ONLY','rows':len(y),'primaryRows':int(representative.sum()),
            'games':len(set(data['game'])),'dates':len(set(data['date'])),
            'candidateAppearances':len(set(zip(data['player'],data['game']))),
            'v1SupportedAppearances':len(set(zip(data['player'][data['v1Supported']],data['game'][data['v1Supported']]))),
            'groups':groups,'monotonicViolations':violations,'promotionAllowed':False,
            'limitations':['Previously examined season; not an unseen final evaluation.',
                'Historical team is from the appearance record, not a timestamped pregame roster.',
                'Final stats may contain later corrections; exact original publication times unavailable.',
                'Synthetic milestones, not historical bookmaker selections. No profitability or SGP-dependence claim.',
                'Missing v1 rows are not filled with fallback predictions.']}
    write(Path(output),result)
    return {k:result[k] for k in ('rows','primaryRows','games','dates','candidateAppearances','v1SupportedAppearances','monotonicViolations')} | {
        'primary':{k:{s:result['groups']['primary'][k][s] for s in ('n','brier','logLoss','ece')} for k in ('production','candidate')}}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('experiment');p.add_argument('output');a=p.parse_args()
    print(json.dumps(evaluate(a.experiment,a.output),indent=2))
