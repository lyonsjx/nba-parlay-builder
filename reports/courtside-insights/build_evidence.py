"""Extract frozen research summaries; never fit/re-evaluate predictions."""
from pathlib import Path
import hashlib,json
R=Path(__file__).resolve().parents[2]
def load(p):return json.loads((R/p).read_text())
def sha(p):return hashlib.sha256((R/p).read_bytes()).hexdigest()
def write(p,v):(R/p).write_text(json.dumps(v,indent=2)+'\n')
result={'version':'courtside-insights-v1','historicalWarning':'2025–26 has already been inspected. These are retrospective comparisons conditional on positive-minute appearances, not a fresh prospective holdout. Calendar dates share players; grouped intervals retain dependence.','studies':{}}
for folder in ['contextual-milestones','expected-minutes']:
 path=f'reports/{folder}/results.json';d=load(path);study={'source':path,'sha256':sha(path),'updatedAt':d['generatedAt'],'modelVersion':d.get('studyVersion',d.get('study')),'period':'2025–26 regular season (reused evaluation)','population':'Original Bayesian 70–90% representative milestones; paired identical cohorts','categories':{}}
 for stat,v in d['metrics'].items():
  contextual=folder=='contextual-milestones';g=v['evaluation']['representative_70_90'] if contextual else v['groups']['primary_70_90'];model=v['selectedContext'].split(':')[0] if contextual else 'minutes_uncertainty';c=g['comparisons'][model]['vsBayesian' if contextual else 'bayesian'];scores=g['scores'];s=scores[model];b=scores['bayesian'];support=all(c['metrics'][metric]['allApproximateUpperBoundsBelowZero'] for metric in ['brier','logLoss'])
  study['categories'][stat]={'model':model,'n':g.get('contracts',g.get('n')),'gameDates':c['dates'],'games':c['games'],'baseline':{k:b[k] for k in ['brier','logLoss','ece']},'candidate':{k:s[k] for k in ['brier','logLoss','ece']},'paired':c['metrics'],'supportedImprovement':support,'developmentGate':v.get('artifactJustifiedOnDevelopment'),'label':'Promising' if support and (not contextual or v['artifactJustifiedOnDevelopment']) else 'Insufficient evidence'}
 if not contextual:study['minutes']={'selected':d['minutes']['selected'],'scores':d['minutes']['scores'],'participationWarning':d['minutes']['participationWarning']}
 result['studies'][folder]=study
result['challengers']={**load('reports/model-challengers/completion.json'),'source':'reports/model-challengers/completion.json','sha256':sha('reports/model-challengers/completion.json')}
write('docs/courtside-insights-evidence.json',result)
print([(k,{s:v['label'] for s,v in d['categories'].items()}) for k,d in result['studies'].items()])
