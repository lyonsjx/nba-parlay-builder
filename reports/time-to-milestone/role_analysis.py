"""Exploratory held-period stratification, never a fitted policy or causal test."""
import json,gzip,collections,statistics
from pathlib import Path
p=Path(__file__).parent;out={}
for metric in ['PTS','REB','AST','FG3M']:
 groups=collections.defaultdict(list)
 with gzip.open(p/'run-v3/data'/f'{metric}.jsonl.gz','rt') as f:
  for line in f:
   r=json.loads(line)
   if r['phase']!='evaluation':continue
   change=abs(r['X'][8])*48;groups['earlier minutes shift ≥5' if change>=5 else 'earlier minutes shift <5'].append(r)
 out[metric]={}
 for name,rs in groups.items():
  hits=[r for r in rs if r['y']==1];late=[r for r in hits if 43<=r['t']<=48]
  out[metric][name]={'nOverlappingThresholdRows':len(rs),'games':len({r['gameId'] for r in rs}),'lateShareOfHits':len(late)/len(hits) if hits else None,'finalHitRate':sum(r['y'] for r in rs)/len(rs),'meanBinaryBrier':statistics.mean((r['p']-r['y'])**2 for r in rs)}
(p/'role-stratification.json').write_text(json.dumps({'status':'exploratory descriptive','definition':'Fixed 5-minute absolute earlier recent-vs-history minutes change; feature X[8]. Not verified injury/coaching evidence. Nested thresholds are not independent. No causal or prospective validation claim.','results':out},indent=2))
