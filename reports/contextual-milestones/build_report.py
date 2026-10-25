"""Render frozen findings and secondary diagnostics; never change model selection."""
from pathlib import Path
import sys,json,csv,hashlib,html
import numpy as np
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));OUT=Path(__file__).parent
from contextual_data import METRICS,FEATURE_NAMES,digest
from contextual_research import load_data,FOLDS,mini
from contextual_model import predict,fit
from contextual_evaluation import take,compare
from joint_evaluation import score,paired_interval
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

def write(name,data):(OUT/name).write_text(json.dumps(data,sort_keys=True,indent=2,allow_nan=False)+'\n')
def esc(value):return html.escape(str(value))
def num(v):return '—' if v is None else f'{v:.6f}'
def pct(v):return '—' if v is None else f'{100*v:.2f}%'
def table(headers,rows):return '<div class="table-wrap"><table><thead><tr>'+''.join(f'<th>{esc(h)}</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join(f'<td>{esc(v)}</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table></div>'

def main():
 r=json.loads((OUT/'results.json').read_text());dev=json.loads((OUT/'development-lock.json').read_text());diagnostics={};calibration={};csvrows=[];summ=[];comparisonrows=[];devrows=[];range_rows=[];calrows=[];gaterows=[];phase_rows=[]
 decisions={'PTS':'Inconclusive: small improvement; intervals include zero; calibration worsens.',
 'REB':'Mixed: evaluation improves; development gate failed. No best REB artifact selected.',
 'AST':'Promising research signal: improves both proper scores beyond calibration; calibration still needs work.',
 'FG3M':'Fails to generalize: selected model worsens both proper scores and calibration.'}
 fig,axes=plt.subplots(2,2,figsize=(10,8));fig.patch.set_facecolor('#f5f8f7')
 for metric,ax in zip(METRICS,axes.ravel()):
  x=r['metrics'][metric];family=x['selectedContext'].split(':')[0];ev=x['evaluation'];g=ev['representative_70_90'];s=g['scores'];comp=g['comparisons'][family]
  summ.append([metric,g['contracts'],family,num(s['bayesian']['brier']),num(s[family]['brier']),num(comp['vsBayesian']['metrics']['brier']['difference']),decisions[metric]])
  for name in ('bayesian',*dev['metrics'][metric]['models']):
   model=dev['metrics'][metric]['models'].get(name);choice=model['developmentChoice'] if model else 'bayesian'
   dscore=dev['metrics'][metric]['pooledOutOfTime'].get(choice,dev['metrics'][metric]['bayesianPooledOutOfTime'])
   v=s[name];row={'metric':metric,'model':name,'ridge':model['ridge'] if model else None,'developmentPrimaryBrier':dscore['primaryBrier'],**{k:v[k] for k in ('n','brier','logLoss','predicted','observed','ece')}};csvrows.append(row)
  for reference,c in comp.items():
   for endpoint,z in c['metrics'].items():
    intervals=[f"[{num(z[k]['lower'])}, {num(z[k]['upper'])}]" if z[k] else 'unavailable' for k in ('2Week','4Week','playerCluster')]
    comparisonrows.append([metric,reference,endpoint,num(z['difference']),*intervals,c['strictOverlapComponents']])
  for f in dev['metrics'][metric]['folds']:
   for model in ('bayesian',dev['metrics'][metric]['calibrationChoice'],x['selectedContext']):
    ss=f['scores'][model];devrows.append([metric,f['trainedThrough'],f['validatedFrom']+' → '+f['validatedThrough'],model,ss['nPrimary'],num(ss['primaryBrier']),num(ss['primaryLogLoss'])])
  for k,v in ev.items():
   if k.startswith('baseline_range_'):
    a=v['scores']['bayesian'];b=v['scores'][family];range_rows.append([metric,k.replace('baseline_range_','').replace('_','–'),a['n'],num(a['brier']),num(b['brier']),num(a['logLoss']),num(b['logLoss'])])
  for model in ('bayesian','calibration',family):
   ss=s[model];calrows.append([metric,model,pct(ss['predicted']),pct(ss['observed']),pct(ss['ece']),num(ss['logLoss'])])
  gates=dev['metrics'][metric]['artifactGate'];gaterows.append([metric,x['selectedContext'],str(all(gates.values())),decisions[metric]])
  data=load_data('2025-26',metric);model=dev['metrics'][metric]['models'][family];ps=predict(model,data);rep=data['representative'];primary=rep&(data['p']>=.7)&(data['p']<.9)
  predcal=predict(dev['metrics'][metric]['models']['calibration'],data)
  diagnostics[metric]={'phases':{},'monthly':{},'artifactReview':{'developmentGatePassed':all(gates.values()),'evaluationDecision':decisions[metric],
    'retainedResearchCandidate':metric=='AST','productionActivation':False,'shadowActivation':False}}
  for label,mask in [('first20',primary&(data['currentN']<20)),('20plus',primary&(data['currentN']>=20))]:
   d=take(data,mask);diagnostics[metric]['phases'][label]={'bayesian':score(data['p'][mask],d['y']),'context':score(ps[mask],d['y']),
      'pairedVsBayesian':compare(d,ps[mask],data['p'][mask]),'pairedVsCalibration':compare(d,ps[mask],predcal[mask])}
  for label,z in diagnostics[metric]['phases'].items():
   ci=z['pairedVsBayesian']['metrics']['brier']['2Week'];phase_rows.append([metric,label,z['bayesian']['n'],num(z['bayesian']['brier']),num(z['context']['brier']),num(z['context']['brier']-z['bayesian']['brier']),f"[{num(ci['lower'])}, {num(ci['upper'])}]" if ci else 'unavailable'])
  for month in sorted({d[:7] for d in data['date']}):
   mask=primary&np.char.startswith(data['date'],month);y=data['y'][mask]
   diagnostics[metric]['monthly'][month]={'n':int(mask.sum()),'brierDifference':float(np.mean((ps[mask]-y)**2-(data['p'][mask]-y)**2)) if len(y) else None}
  calibration[metric]=[]
  centers=[];observed=[];basepred=[];contextpred=[]
  for lo,hi in ((.7,.75),(.75,.8),(.8,.85),(.85,.9)):
   mask=rep&(data['p']>=lo)&(data['p']<hi);y=data['y'][mask];ds=data['date'][mask].tolist()
   if not len(y):continue
   b=float(data['p'][mask].mean());c=float(ps[mask].mean());o=float(y.mean())
   calibration[metric].append({'baselineBand':[lo,hi],'n':len(y),'observed':o,'bayesianMean':b,'contextMean':c,
     'bayesianGapInterval':paired_interval(ds,data['p'][mask]-y,repetitions=2000,block_weeks=2,seed=20261024),
     'contextGapInterval':paired_interval(ds,ps[mask]-y,repetitions=2000,block_weeks=2,seed=20261024)})
   centers.append((lo+hi)/2);observed.append(o);basepred.append(b);contextpred.append(c)
  ax.plot([.65,.95],[.65,.95],color='#aebaba',linestyle='--',linewidth=1)
  ax.plot(basepred,observed,'o-',label='Bayesian',color='#244650');ax.plot(contextpred,observed,'s-',label='Context (development-selected)',color='#ba581f')
  ax.set_title(metric);ax.set_xlabel('Mean prediction within original-baseline band');ax.set_ylabel('Observed milestone frequency');ax.set_xlim(.66,.95);ax.set_ylim(.6,.95);ax.grid(alpha=.15)
 axes[0,0].legend(fontsize=8);fig.suptitle('Calibration on common 70–90% baseline cohorts · reused 2025–26',fontsize=13);fig.tight_layout(rect=(0,0,1,.95));fig.savefig(OUT/'calibration.png',dpi=160);plt.close(fig)
 # Development OOF grouped diagnostics reuse locked settings; scores must match lock.
 oof={}
 for metric in METRICS:
  raw=load_data('2024-25',metric);data=take(raw,raw['representative']);selection=dev['metrics'][metric];family=selection['selectedContext'].split(':')[0]
  pieces=[];context=[];cal=[]
  for j,(until,start,end) in enumerate(FOLDS):
   train=take(data,data['date']<=until);valid=take(data,(data['date']>=start)&(data['date']<=end));m=fit(train,family,float(selection['selectedContext'].rsplit(':',1)[1]));p=predict(m,valid)
   assert np.isclose(mini(valid,p)['primaryBrier'],selection['folds'][j]['scores'][selection['selectedContext']]['primaryBrier'],rtol=0,atol=1e-14)
   c=predict(fit(train,'calibration',float(selection['calibrationChoice'].rsplit(':',1)[1])),valid)
   mask=(valid['p']>=.7)&(valid['p']<.9);pieces.append(take(valid,mask));context.append(p[mask]);cal.append(c[mask])
  combined={k:np.concatenate([d[k] for d in pieces]) for k in pieces[0]};p=np.concatenate(context);c=np.concatenate(cal)
  oof[metric]={'vsBayesian':compare(combined,p,combined['p']),'vsCalibration':compare(combined,p,c),'warning':'Selected on these same out-of-time folds; uncertainty is selection-optimistic development evidence, not independent confirmation.'}
 write('development-diagnostics.json',oof);write('calibration-results.json',calibration);write('category-diagnostics.json',diagnostics)
 with (OUT/'model-comparisons.csv').open('w') as f:
  w=csv.DictWriter(f,fieldnames=csvrows[0].keys());w.writeheader();w.writerows(csvrows)
 # Proper-score comparison figure with the primary approximate interval only.
 fig,ax=plt.subplots(figsize=(9,4.5));values=[];errors=[]
 for metric in METRICS:
  x=r['metrics'][metric];family=x['selectedContext'].split(':')[0];z=x['evaluation']['representative_70_90']['comparisons'][family]['vsBayesian']['metrics']['brier'];values.append(z['difference']);errors.append([z['difference']-z['2Week']['lower'],z['2Week']['upper']-z['difference']])
 ax.axvline(0,color='#9aabaa',linewidth=1);ax.errorbar(values,range(4),xerr=np.asarray(errors).T,fmt='o',color='#116b52',capsize=5);ax.set_yticks(range(4),METRICS);ax.invert_yaxis();ax.set_xlabel('Context minus Bayesian Brier · negative favors context');ax.set_title('70–90% milestones · approximate paired two-week 95% intervals');ax.grid(axis='x',alpha=.2);fig.tight_layout();fig.savefig(OUT/'paired-brier.png',dpi=160);plt.close(fig)
 notes='''<p class="warning"><strong>Research only.</strong> Production probabilities, optimizer, current shadow experiment, registry and deployment are unchanged. 2025–26 was already inspected in earlier research; it is a reused retrospective evaluation, not a fresh holdout.</p>
 <p>Context adds a small, category-specific signal. Assists are the most consistent candidate for further research. Points are inconclusive; rebounds improve on the reused evaluation but failed the development consistency gate; threes fail to generalize. No category establishes a production-ready improvement in both proper scores and calibration.</p>'''
 body=f'''<header><p class="eyebrow">COURTSIDE · OFFLINE RESEARCH · contextual-study-v1</p><h1>Does matchup context improve milestone probabilities?</h1><p>Chronological development on 2024–25; frozen retrospective evaluation on 2025–26. Individual player milestones only.</p></header>{notes}
 <section><h2>Main finding: a modest signal in assists</h2><p>Assists improve Brier from 0.164648 to 0.163951 (0.42% relative improvement), and improve log loss beyond calibration alone. The approximate temporal and player-cluster intervals favor the selected opponent model. These are conditional sensitivity intervals: the strict shared-player/game/date graph has one component, so a fully overlap-independent confidence interval is unavailable.</p>
 {table(['Stat','Contracts','Development-selected family','Bayesian Brier','Context Brier','Δ Brier','Interpretation'],summ)}<img src="paired-brier.png" alt="Paired Brier differences and approximate two-week intervals"><p>Negative differences favor context. Scores use the same contracts: one baseline-nearest-80% milestone per player-game-stat, then retain baseline probabilities ≥70% and &lt;90%. Results do not measure SGP joint probability, sportsbook acceptance, expected profit or ROI.</p></section>
 <section><h2>Chronology and model selection</h2><p>2023–24 supplies prior player/team history. Fold 1 trains through Dec 31, 2024 and validates Jan 1–Feb 14, 2025. Fold 2 trains through Feb 14 and validates Feb 15–Apr 13. Every feature, including validation-period history, advances only after an entire date completes. Training standardization uses training rows only. Select each family’s ridge, and the best context family per category, using pooled out-of-time 70–90% Brier. Refit selected settings on all 2024–25 appearances, freeze the lock, then evaluate 2025–26 without tuning. The second fold legitimately includes earlier validation outcomes as past training data.</p>
 <p>This procedure was specified and executed during retrospective research; it was not prospectively preregistered. Earlier work already inspected both historical seasons. Reusing 2025–26 limits the strength of all conclusions.</p>
 <details><summary>Chronological fold results</summary>{table(['Stat','Training through','Validation period','Model','70–90% n','Brier','Log loss'],devrows)}</details>
 <p>Development artifact gate: at least 0.0001 pooled Brier improvement versus both Bayesian and calibration-only, lower Brier in both folds versus both, and no worse pooled log loss versus either. This is a research screening rule, not a significance test.</p>{table(['Stat','Frozen choice','Development gate passed','Evaluation review'],gaterows)}</section>
 <section><h2>Six regularized approaches and a fair baseline</h2><p>The original Bayesian posterior is preserved as a logit offset in every model. Calibration-only learns an intercept and slope correction. Schedule ridge adds home, rest, team pace/form/support. Opponent ridge adds the opponent’s lagged allowed rates, pace, form, rest and support. Context offset keeps baseline slope fixed; context ridge also learns a regularized slope correction. Nonlinear context adds squared rate deviations and home interactions. All correction coefficients use L2 penalties; intercept penalty is one tenth of ridge. Ridge candidates are 0.001, 0.01 and 0.1, chosen separately by category and family. A positive baseline slope floor maintains ordered milestone probabilities.</p>
 <p>Every fit uses one appearance contract per category. No player ID, target outcome, current-game minutes, injury history or lineup information enters the feature matrix. Full threshold grids are evaluated only as a secondary, correlated diagnostic. Models are not trained to estimate game participation or DNP risk.</p>
 <details><summary>All model comparisons in the primary band</summary>{table(['Stat','Model','Ridge','Development Brier','Evaluation Brier','Log loss','ECE'],[[q['metric'],q['model'],q['ridge'],num(q['developmentPrimaryBrier']),num(q['brier']),num(q['logLoss']),pct(q['ece'])] for q in csvrows])}</details></section>
 <section><h2>Calibration: proper-score gains do not fix everything</h2><p>On the 70–90% cohorts, all four development-selected contextual models have worse ten-bin ECE than the Bayesian baseline. For assists, mean prediction is 79.72% while observed frequency is 79.04%; ECE rises from 0.54% to 0.70%. The threes model becomes substantially overconfident. Improved Brier/log loss can coexist with worse coarse-bin calibration; do not describe these candidates as globally better calibrated.</p>
 {table(['Stat','Model','Mean prediction','Observed','ECE (10 bins)','Log loss'],calrows)}<img src="calibration.png" alt="Calibration by common baseline bands for four stat categories"><p>Each plotted point uses a common original-baseline band (70–75, 75–80, 80–85, 85–90%). The JSON includes per-band support and grouped intervals for signed calibration gaps. ECE in the table uses each model’s own ten prediction bins on that same primary cohort; it is bin-sensitive.</p>
 <details><summary>Performance by original probability range</summary>{table(['Stat','Baseline range','n','Bayesian Brier','Context Brier','Bayesian log loss','Context log loss'],range_rows)}</details></section>
 <section><h2>Statistical uncertainty and dependence</h2><p>Differences are paired on identical contracts. Two-week circular moving calendar blocks retain all games, players and contracts on each sampled date; four-week blocks are a sensitivity check. Player-cluster bootstrap retains a player’s complete history as another sensitivity. Each uses 2,000 replicates and seed 20261024. None independently removes every source of cross-player and temporal dependence. Strict transitive shared-player/game/date clustering produces one component in each primary category, so its interval is unavailable. All reported intervals condition on the frozen fit; they omit training/model-selection uncertainty and have no multiplicity correction. Treat them as research evidence rather than confirmatory significance.</p>
 <details><summary>Paired Brier and log-loss differences, versus both controls</summary>{table(['Stat','Reference','Score','Difference','2-week 95%','4-week 95%','Player sensitivity 95%','Strict components'],comparisonrows)}</details>
 <h3>Early-season relevance</h3><p>Within the same 70–90% band, the points correction worsens the first 20 current-season appearances, despite a small overall gain. Assists improve in both phases and all seven evaluated calendar months; rebounds improve in both phases but failed development consistency. Threes worsen in both phases. Monthly slices are descriptive and correlated.</p>{table(['Stat','Current appearances','n','Bayesian Brier','Context Brier','Difference','2-week 95%'],phase_rows)}<p>Development diagnostics also include grouped comparisons, explicitly marked optimistic because model selection used those folds. Monthly and early-season (&lt;20 current appearances) results are in category-diagnostics.json. There is no invented power guarantee or independent effective sample size based on contract count.</p></section>
 <section><h2>Inputs, leakage checks and practical limits</h2><p>Three archived NBA LeagueGameLog seasons each contain 1,230 games. Paired team reconstruction validates two teams, at least five player rows per side, player uniqueness, score/win consistency, matchup identity and summed-minute completeness. Context uses only dates strictly earlier than the prediction date, including all prior-season inputs. Same-date final statistics are withheld across the entire slate. Zero context date violations occurred. All 1,509,405 four-category Bayesian contract probabilities and outcomes match the original replay exactly.</p>
 <p>Defense and pace are box-score proxies rather than official possession-based NBA ratings. Allowed rates use summed player statistics per 48 estimated minutes; player rebound totals omit team rebounds. Team trends shrink toward prior-season team averages, and recent form uses earlier games only. Inputs are downloaded final archives, not immutable as-published historical snapshots, so later NBA scoring corrections cannot be ruled out.</p>
 <p>The archive identifies players who eventually appeared. Results are conditional on playing and historical minutes eligibility; there is no contemporaneous roster/injury coverage to establish deployable pregame participation forecasts. There are no historical odds or real sportsbook offers in this experiment. Novel contracts, changed rosters, playoffs and live bets remain outside the tested domain.</p></section>
 <section><h2>Artifacts and decision</h2><p>The assists artifact is retained as a versioned research candidate. Points and threes files preserve the development-frozen parameters for audit; points remains inconclusive and threes failed evaluation. Rebounds has fitted parameters in the development lock for reproduction but no selected standalone artifact because its development gate failed. The separate artifact-review.json records these decisions without modifying frozen parameters. Nothing was registered, activated, deployed, or added to the current shadow experiment.</p>
 <p>A reasonable future research step is a separately authorized, newly versioned prospective assists-only study, with calibration and participation coverage specified before seeing outcomes. This report creates no collection schedule and changes no existing experiment.</p></section>
 <section><h2>Reproduce and inspect</h2><p><a href="feature-definitions.md">Feature definitions</a> · <a href="reproducibility.md">Reproduction instructions</a> · <a href="results.json">All evaluation results</a> · <a href="development-lock.json">Frozen development lock</a> · <a href="model-comparisons.csv">Comparison CSV</a> · <a href="calibration-results.json">Calibration diagnostics</a> · <a href="category-diagnostics.json">Season phase/month diagnostics</a> · <a href="development-diagnostics.json">Development uncertainty</a> · <a href="artifact-review.json">Artifact review and hashes</a> · <a href="historical-replay.json">Exact historical replay</a> · <a href="test-results.json">Regression results</a> · <a href="preservation.json">Preservation verification</a></p><p>Production estimator, historical backtests, frozen artifacts, Model Health and shadow source hashes are preserved. Only README documentation and new isolated research files were added.</p></section>'''
 css='''*{box-sizing:border-box}body{margin:0;background:#f3f7f5;color:#17343a;font:16px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}main{max-width:1250px;margin:auto;padding:40px 30px}header{padding:26px 0}h1{font-size:clamp(30px,4vw,48px);line-height:1.15;max-width:1000px;margin:12px 0}h2{font-size:25px;line-height:1.3}.eyebrow{letter-spacing:.13em;font-size:12px;font-weight:700;color:#12664d}section{background:white;border:1px solid #cfddd5;border-radius:12px;padding:25px;margin:22px 0}p{max-width:1050px}.warning{background:#fff3da;border:1px solid #dfc78e;padding:18px;border-radius:9px}table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:11px 10px;border-bottom:1px solid #dce6e1;text-align:left;vertical-align:top}th{background:#edf4f0}.table-wrap{overflow:auto;margin:16px 0}img{display:block;max-width:100%;height:auto;margin:20px auto}a{color:#006c50;text-underline-offset:3px}summary{cursor:pointer;padding:14px 0;font-weight:700}details{border-top:1px solid #dce6e1;margin-top:16px}@media(max-width:600px){main{padding:20px 12px}section{padding:16px}body{font-size:15px}}'''
 (OUT/'report.html').write_text('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Courtside — Contextual Milestone Research</title><style>'+css+'</style><main>'+body+'</main></html>')
 review={metric:diagnostics[metric]['artifactReview'] for metric in METRICS}
 write('artifact-review.json',{'decisions':review,'standaloneArtifacts':{p.name:digest(p) for p in OUT.glob('contextual-milestones-v1-*.json')},
  'developmentLockSha256':digest(OUT/'development-lock.json'),'baselineSourceSha256':digest(ROOT/'recommendations.py'),
  'productionChanged':False,'existingShadowChanged':False,'registryChanged':False,'deployment':False})
 print('Rendered report and diagnostic exports',flush=True)
if __name__=='__main__':main()
