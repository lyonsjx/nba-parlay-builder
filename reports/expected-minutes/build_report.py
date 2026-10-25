"""Render frozen findings and supplementary diagnostics without model selection."""
from pathlib import Path
import sys,json,csv,html
import numpy as np
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));OUT=Path(__file__).parent
from expected_minutes_data import FEATURES,ROLES,BASELINES
from expected_minutes_research import load,select,attach,minute_score,minute_comparison,FOLDS,mini
from expected_minutes_model import predict_probability,fit_probability
from contextual_data import METRICS
from contextual_evaluation import compare
from contextual_model import fit as context_fit,predict as context_predict
from joint_evaluation import paired_interval,score
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

def write(name,value):(OUT/name).write_text(json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n')
def num(x):return '—' if x is None else f'{x:.6f}'
def short(x):return '—' if x is None else f'{x:.3f}'
def pct(x):return '—' if x is None else f'{100*x:.2f}%'
def esc(x):return html.escape(str(x))
def table(headers,rows):return '<div class="table-wrap"><table><thead><tr>'+''.join(f'<th>{esc(h)}</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join(f'<td>{esc(v)}</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table></div>'
def csvwrite(name,rows):
 with (OUT/name).open('w') as f:w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)

def main():
 result=json.loads((OUT/'results.json').read_text());lock=json.loads((OUT/'development-lock.json').read_text());seed=json.loads((OUT/'minutes-selection.json').read_text());cross=json.loads((OUT/'minutes-crossfit.json').read_text());minutes=result['minutes']
 data=load('2025-26')
 with np.load(OUT/'data/2025-26-minutes-forecasts.npz') as z:unc={k:z[k] for k in z.files}
 errors=[]
 for i in range(len(data['actual'])):
  errors.append({'date':str(data['date'][i]),'playerId':str(data['player'][i]),'gameId':str(data['game'][i]),'role':str(data['role'][i]),'predictedMinutes':float(unc['point'][i]),
   'actualMinutes':float(data['actual'][i]),'errorPredictedMinusActual':float(unc['point'][i]-data['actual'][i]),'lower80':float(unc['lower'][i]),'upper80':float(unc['upper'][i]),'calibrationThrough':str(unc['calibrationThrough'][i])})
 csvwrite('minutes-errors.csv',errors)
 modelrows=[]
 for name,s in minutes['scores']['all'].items():
  if name=='selected':continue
  d=seed['pooled'][name];modelrows.append({'model':name,'selectedBefore2024':name==seed['selected'],'seedDevelopmentMAE':d['mae'],'seedDevelopmentRMSE':d['rmse'],
       'evaluationMAE':s['mae'],'evaluationRMSE':s['rmse'],'evaluationBias':s['bias']})
 csvwrite('minutes-model-comparison.csv',modelrows)
 role_minutes=[];coverage=[]
 for role,scores in minutes['scores'].items():
  s=scores['selected'];last=scores['last10'];z=minutes['comparisons'][role]['last10'];u=minutes['uncertainty'][role]
  role_minutes.append([role,s['n'],short(s['mae']),short(s['rmse']),short(last['mae']),short(z['maeDifference']),str([round(v,4) for v in z['intervals']['2Week']['mae']]),pct(u['empiricalCoverage']),short(u['meanWidth'])])
  mask=np.ones(len(data['actual']),bool) if role=='all' else np.isin(data['role'],['new_team','minutes_up','minutes_down']) if role=='role_change' else data['role']==role
  hit=((data['actual'][mask]>=unc['lower'][mask])&(data['actual'][mask]<=unc['upper'][mask])).astype(float)
  ci=paired_interval(data['date'][mask].tolist(),hit,repetitions=2000,block_weeks=2,seed=20261024)
  coverage.append({'role':role,**u,'coverageTwoWeekInterval':ci})
 write('minutes-uncertainty.json',coverage)
 # Development OOF minutes comparisons and baselines are pre-outcome projections.
 md=load('2024-25')
 with np.load(OUT/'data/2024-25-minutes-forecasts.npz') as z:dev_unc={k:z[k] for k in z.files}
 dev_minutes={'selected':minute_score(md['actual'],dev_unc['point']),'baselines':{b:minute_score(md['actual'],md[b]) for b in BASELINES},
  'paired':{b:minute_comparison(md,dev_unc['point'],md[b]) for b in ('last10','season_blend')}}
 write('development-minutes-results.json',dev_minutes)
 # Plots: minutes point errors and probability paired effects.
 fig,axes=plt.subplots(1,2,figsize=(11,6));names=[r['model'] for r in modelrows];vals=[r['evaluationMAE'] for r in modelrows];color=['#087c60' if n==seed['selected'] else '#c7d5d0' for n in names]
 axes[0].barh(names,vals,color=color);axes[0].invert_yaxis();axes[0].set_xlabel('MAE, minutes · smaller is better');axes[0].set_title('Reused 2025–26 evaluation')
 err=unc['point']-data['actual'];axes[1].hist(err,bins=np.arange(-35,36,2),color='#244650');axes[1].axvline(0,color='#d88535');axes[1].set_xlabel('Projected minus actual minutes');axes[1].set_ylabel('Appearances');axes[1].set_title('Selected recent-weighted average')
 fig.tight_layout();fig.savefig(OUT/'minutes-errors.png',dpi=160);plt.close(fig)
 figure,axes=plt.subplots(2,2,figsize=(10,8));summary=[];allmodels=[];roles=[];ranges=[];paired=[];calibration={};development=[];oof={}
 for metric,ax in zip(METRICS,axes.ravel()):
  entry=result['metrics'][metric];groups=entry['groups'];g=groups['primary_70_90'];s=g['scores'];b=s['bayesian']['brier'];combo=s['combined']['brier'];ci=g['comparisons']['combined']['bayesian']['metrics']['brier']['2Week']
  summary.append([metric,g['n'],num(b),num(s['matchup']['brier']),num(s['minutes_uncertainty']['brier']),num(combo),f'{100*(b-combo)/b:.2f}%',f"[{num(ci['lower'])}, {num(ci['upper'])}]"])
  for name,z in s.items():allmodels.append({'metric':metric,'model':name,'n':z['n'],'brier':z['brier'],'logLoss':z['logLoss'],'predicted':z['predicted'],'observed':z['observed'],'ece':z['ece']})
  for label,v in groups.items():
   if label.startswith('role_'):
    ss=v['scores'];roles.append([metric,label,v['n'],num(ss['bayesian']['brier']),num(ss['matchup']['brier']),num(ss['role_only']['brier']),num(ss['minutes_uncertainty']['brier']),num(ss['combined']['brier']),num(ss['combined']['brier']-ss['bayesian']['brier'])])
   if label.startswith('range_'):
    ss=v['scores'];ranges.append([metric,label.replace('range_',''),v['n'],num(ss['bayesian']['brier']),num(ss['minutes_uncertainty']['brier']),num(ss['combined']['brier'])])
  for candidate,refs in g['comparisons'].items():
   for reference,c in refs.items():
    for endpoint,z in c['metrics'].items():
     row=[metric,candidate,reference,endpoint,num(z['difference'])]
     for k in ('2Week','4Week','playerCluster'):row.append(f"[{num(z[k]['lower'])}, {num(z[k]['upper'])}]" if z[k] else 'unavailable')
     paired.append(row)
  raw,frozen=attach('2025-26',metric,unc)
  with np.load(OUT/'data'/f'2025-26-{metric}-probabilities.npz') as z:preds={k:z[k] for k in z.files}
  calibration[metric]={}
  for name in ('bayesian','matchup','minutes_uncertainty','combined'):
   observed=[];predicted=[];rows=[]
   for lo,hi in ((.7,.75),(.75,.8),(.8,.85),(.85,.9)):
    mask=raw['representative']&(raw['p']>=lo)&(raw['p']<hi);p=preds[name][mask];y=raw['y'][mask]
    if not len(y):continue
    observed.append(float(y.mean()));predicted.append(float(p.mean()));rows.append({'baselineBand':[lo,hi],'n':len(y),'predicted':float(p.mean()),'observed':float(y.mean()),
      'signedGapTwoWeekInterval':paired_interval(raw['date'][mask].tolist(),p-y,repetitions=2000,block_weeks=2,seed=20261024)})
   calibration[metric][name]=rows
   ax.plot(predicted,observed,marker='o',label=name)
  ax.plot([.65,.95],[.65,.95],'--',color='#a8b6b0');ax.set_xlim(.65,.95);ax.set_ylim(.6,.95);ax.set_title(metric);ax.set_xlabel('Mean probability within common baseline bands');ax.set_ylabel('Observed milestone frequency');ax.grid(alpha=.2)
  # Verify chronological selected model folds and grouped development results.
  raw24,ctx24=attach('2024-25',metric,dev_unc);d24=select(raw24,raw24['representative']);pieces=[];predparts={k:[] for k in ('bayesian','matchup','minutes_uncertainty','combined')}
  for idx,(until,start,end) in enumerate(FOLDS):
   train=select(d24,d24['date']<=until);valid=select(d24,(d24['date']>=start)&(d24['date']<=end));ps={'bayesian':valid['p'],'matchup':context_predict(context_fit(train,ctx24['family'],ctx24['ridge']),valid)}
   for kind in ('minutes_uncertainty','combined'):
    ridge=lock['metrics'][metric]['models'][kind]['ridge'];ps[kind]=predict_probability(fit_probability(train,kind,ridge),valid)
    expected=lock['metrics'][metric]['folds'][idx]['scores'][f'{kind}:{ridge}']['brier'];assert abs(mini(valid,ps[kind])['brier']-expected)<1e-14
   for name,p in ps.items():z=mini(valid,p);development.append([metric,until,start+' → '+end,name,z['n'],num(z['brier']),num(z['logLoss'])])
   mask=(valid['p']>=.7)&(valid['p']<.9);pieces.append(select(valid,mask))
   for name in predparts:predparts[name].append(ps[name][mask])
  joined={k:np.concatenate([d[k] for d in pieces]) for k,v in pieces[0].items() if isinstance(v,np.ndarray)};pp={k:np.concatenate(v) for k,v in predparts.items()}
  oof[metric]={'minutesVsBayesian':compare(joined,pp['minutes_uncertainty'],pp['bayesian']),'combinedVsMatchup':compare(joined,pp['combined'],pp['matchup']),
    'selectionWarning':'Model/ridge selection used these folds. These are selection-optimistic development diagnostics, not independent evaluation.'}
 axes[0,0].legend(fontsize=8);figure.suptitle('Milestone calibration on fixed baseline 70–90% cohorts');figure.tight_layout(rect=(0,0,1,.96));figure.savefig(OUT/'calibration.png',dpi=160);plt.close(figure)
 csvwrite('milestone-model-comparisons.csv',allmodels);write('calibration-results.json',calibration);write('development-milestone-diagnostics.json',oof)
 fig,ax=plt.subplots(figsize=(10,5))
 for offset,model,color in [(-.12,'minutes_uncertainty','#a65822'),(.12,'combined','#087c60')]:
  means=[];errors=[]
  for m in METRICS:
   z=result['metrics'][m]['groups']['primary_70_90']['comparisons'][model]['bayesian']['metrics']['brier'];means.append(z['difference']);errors.append([z['difference']-z['2Week']['lower'],z['2Week']['upper']-z['difference']])
  ax.errorbar(means,np.arange(4)+offset,xerr=np.array(errors).T,fmt='o',label=model,color=color,capsize=4)
 ax.axvline(0,color='#99aaa2');ax.set_yticks(np.arange(4),METRICS);ax.invert_yaxis();ax.set_xlabel('Brier difference versus Bayesian · negative favors experiment');ax.set_title('70–90% milestones · approximate paired two-week 95% intervals');ax.legend();ax.grid(axis='x',alpha=.2);fig.tight_layout();fig.savefig(OUT/'paired-brier.png',dpi=160);plt.close(fig)
 caltable=[[x['metric'],x['model'],num(x['logLoss']),pct(x['predicted']),pct(x['observed']),pct(x['ece'])] for x in allmodels if x['model'] in ('bayesian','matchup','minutes_uncertainty','combined')]
 body=f'''<header><p class="eyebrow">COURTSIDE · EXPECTED-MINUTES-V1 · OFFLINE RESEARCH</p><h1>Can pregame minutes and role information improve milestone predictions?</h1><p>Separate validation of minutes projections, uncertainty and PTS/REB/AST/FG3M probabilities.</p></header>
 <p class="warning"><strong>Research only.</strong> No production predictions, frozen models, registry entries or ongoing prospective shadow experiment were changed. Historical seasons, including 2025–26, were previously inspected. This is retrospective research, not a fresh holdout.</p>
 <section><h2>Finding: minutes and role information add useful historical signal</h2><p>In the fixed 70–90% baseline band, minutes/role adjustments improve proper scores for points, rebounds and assists. Combined matchup-plus-minutes models improve further relative to the frozen matchup comparators. Gains are larger among players with historical role changes. Assists show the clearest combination of proper-score and calibration improvement. Threes remain inconclusive against the original Bayesian model, and their calibration worsens.</p>
 {table(['Stat','Contracts','Bayesian Brier','Matchup Brier','Minutes + uncertainty','Combined Brier','Combined relative gain','Combined Δ 95% (2-week)'],summary)}
 <img src="paired-brier.png" alt="Paired Brier differences for minutes and combined models">
 <p>Each category uses the same representative milestone nearest 80% under the original Bayesian estimator, then keeps baseline probabilities ≥70% and &lt;90%. The minutes model includes pregame role features; role-only controls below test the incremental contribution of projection/distribution summaries. No odds, SGP joint estimates, profits or wager outcomes are evaluated.</p></section>
 <section><h2>Minutes projection: a recent-weighted average wins the locked selection</h2><p>The 2023–24 chronological selection chose an exponentially weighted average of the last ten appearances, with weights 0.85ᶦ from most recent to oldest. On 16,269 evaluated 2025–26 appearances, MAE is 4.587 minutes and RMSE 6.044. Last-ten average MAE is 4.715; season-blended MAE is 4.968. The selected model’s average absolute-error advantage over last-ten is 0.128 minutes (approximate two-week 95% interval −0.168 to −0.099).</p>
 <p>Ridge and Huber regressions were also tested. Fixed Huber(0.01) reaches MAE 4.481 and fixed ridge(0.01) reaches RMSE 5.872 on the later reused evaluation, outperforming the locked choice. We report this diagnostic honestly and do not switch models after observing evaluation outcomes. The initial 2023–24 selection lacks 2022–23 history, so previous-season feature quality differs from later years; this limits how strongly it can select a model for the mature feature set. Previous-season-only is excluded from selection because its actual prior data are unavailable there.</p>
 {table(['Model','Selected in 2023–24','Selection MAE','Selection RMSE','2025–26 MAE','2025–26 RMSE','Bias'],[[r['model'],r['selectedBefore2024'],short(r['seedDevelopmentMAE']),short(r['seedDevelopmentRMSE']),short(r['evaluationMAE']),short(r['evaluationRMSE']),short(r['evaluationBias'])] for r in modelrows])}
 <img src="minutes-errors.png" alt="Minutes model MAE comparison and selected projection error distribution">
 <p>The selected EWMA has no fitted regression weights. Its monthly cross-fitting path therefore reads earlier history directly; the same protocol fits only earlier dates when benchmarking learned candidates. No target-game actual minutes are accepted by the feature function. Point predictions are bounded to 0–48 minutes; three actual appearances exceeded 48 and remain in error scoring.</p></section>
 <section><h2>Uncertainty: plausible ranges, not precise playing-time promises</h2><p>Frozen empirical residuals from earlier out-of-time forecasts form an asymmetric conditional distribution. Errors are standardized by max(3, earlier last-ten minutes SD), grouped by pregame role when at least 100 calibration errors exist, otherwise pooled. Ten deterministic residual quantiles summarize the distribution. The nominal 80% interval achieved 80.08% empirical coverage, with mean width 14.92 minutes. Wide intervals are a material limitation: an average 4.6-minute point error is substantial for individual props.</p>
 {table(['Pregame role','n','MAE','RMSE','Last10 MAE','MAE Δ','2-week 95% Δ','80% coverage','Mean interval width'],role_minutes)}
 <p>Intervals use only calibration errors whose dates precede the forecast. The bank starts with 2023–24 out-of-time residuals, updates after whole dates during 2024–25 cross-fitting, and freezes before 2025–26. It never updates from evaluation outcomes. Bounds are 0–60 minutes; this is an empirical distribution conditional on appearing, not an injury/DNP probability model or a formal finite-sample coverage guarantee. Grouped coverage intervals and interval scores are exported in minutes-uncertainty.json.</p></section>
 <section><h2>How minutes enter milestone probabilities</h2><p>The original Bayesian probability remains a fixed logit offset. Each category learns its own regularized logistic correction. Minutes features compare the projected distribution with earlier season-blended minutes: bounded tanh shifts, squared shifts, chances of being at least five minutes above/below reference, interval width and historical variability. Point-only ablations use separate positive/negative squared deviations. These are learned statistical features; we never multiply points/rebounds/assists/threes by a minutes ratio or impose a constant per-minute production rate.</p>
 <p>Controls include Bayesian alone, the exact frozen matchup model, calibration-only, role-only, point-minutes, uncertainty-minutes, a refitted context-only control and combined context-plus-minutes. Combined and context-only use the same prior-selected contextual feature family; each regularization strength is selected on development dates only. The old matchup parameters and hashes are preserved, including categories that performed poorly in the earlier study.</p>
 <details><summary>All probability-model comparisons in the same 70–90% cohort</summary>{table(['Stat','Model','n','Brier','Log loss','ECE'],[[q['metric'],q['model'],q['n'],num(q['brier']),num(q['logLoss']),pct(q['ece'])] for q in allmodels])}</details>
 <p>Raw role information explains a substantial part of the gain. Adding the uncertainty/projection summaries beyond role-only helps PTS and AST modestly; the REB difference is essentially zero, and FG3M is slightly worse. Point-only adjustments outperform uncertainty summaries on PTS and REB Brier. Explicit uncertainty is useful to report and model, but it does not automatically improve every score.</p></section>
 <section><h2>Are gains concentrated in role changes?</h2><p>Yes, particularly for points and rebounds. In the primary band, combined-versus-Bayesian Brier differences for role-change players are approximately −0.00398 PTS, −0.00544 REB and −0.00404 AST. Stable-role differences are smaller. These are pregame categories derived from historical team continuity, recent minutes shifts and variability; they are not diagnoses or inferred injury labels. Category counts overlap only in the additional aggregate “role_change” row.</p>
 <details><summary>Complete role-category milestone results</summary>{table(['Stat','Role','n','Bayesian','Matchup','Role only','Minutes uncertainty','Combined','Combined − Bayesian'],roles)}</details>
 <p>new_team: fewer than ten consecutive earlier appearances with this team plus a recorded team change. minutes_up/down: last-five mean differs from available prior-season mean by at least five minutes and 20%. stable: otherwise last-ten coefficient of variation ≤0.20. variable: remaining cases. Priority follows that order. “Role change” is new_team/up/down. A persistent prior-season shift can stay in an up/down category; it is not necessarily a change in the latest week.</p></section>
 <section><h2>Calibration and probability ranges</h2><p>Combined PTS and AST have lower ten-bin ECE than Bayesian; AST improves from 0.54% to 0.28%. REB ECE worsens from 0.90% to 1.23%, despite better proper scores. FG3M ECE worsens from 1.24% to 2.45%. Do not label all four models better calibrated. Signed-gap intervals on common baseline bands are in calibration-results.json; coarse-bin ECE is itself bin-sensitive.</p>
 {table(['Stat','Model','Log loss','Mean prediction','Observed','ECE'],caltable)}<img src="calibration.png" alt="Calibration on common probability bands across four stat categories">
 <details><summary>Results outside and inside the optimizer’s range</summary>{table(['Stat','Baseline range','n','Bayesian Brier','Minutes Brier','Combined Brier'],ranges)}</details>
 <p>Ranges use the original baseline, so methods cannot improve by selecting different rows. All-range representatives are secondary diagnostics. The optimizer’s selected real-market population and parlay dependence are not validated by this synthetic study.</p></section>
 <section><h2>Chronology and leakage prevention</h2><p>Minutes-method selection uses two expanding 2023–24 folds: train through Dec 31, validate Jan 1–Feb 14; train through Feb 14, validate Feb 15–Apr 14. The selected method then produces 2024–25 forecasts at monthly boundaries using strictly earlier eligible histories/training dates. Residual calibration advances only after an entire date. A final selected minutes model and residual bank freeze through Apr 13, 2025. The selected EWMA itself requires no supervised fitting.</p>
 <p>Probability-model ridge selection uses two 2024–25 folds: train through Dec 31, validate Jan 1–Feb 14; train through Feb 14, validate Feb 15–Apr 13. Training rows contain only out-of-time minutes projections, preventing actual-minute target leakage into the probability model. Context models are refitted on training dates when producing development comparison predictions. Final probability models refit on all eligible 2024–25 representatives and freeze before evaluation.</p>
 <details><summary>Chronological probability development results</summary>{table(['Stat','Training through','Validation','Model','n','Brier','Log loss'],development)}</details>
 <p>Earlier research already examined these seasons and selected the contextual families. The chronology prevents direct future-statistic leakage but does not erase retrospective hypothesis/model-selection reuse. Development confidence intervals are explicitly selection-optimistic. No parameter was retuned on 2025–26.</p></section>
 <section><h2>Uncertainty and statistical limits</h2><p>All loss comparisons use identical appearances/contracts. Two-week moving calendar-block bootstrap keeps games/dates and nested contracts together; four-week blocks and player-cluster resampling are sensitivities. MAE, RMSE and proper-score differences are paired; RMSE differences are recomputed from grouped squared-error means in each bootstrap. Each interval uses 2,000 replicates and seed 20261024. Repeated players connect the strict shared-player/game/date graph into one component, so a fully overlap-independent interval is unavailable. Approximate intervals condition on frozen fits, omit training/model-selection uncertainty and have no multiplicity adjustment.</p>
 <details><summary>Paired primary milestone comparisons against all controls</summary>{table(['Stat','Candidate','Reference','Score','Difference','2-week 95%','4-week 95%','Player sensitivity 95%'],paired)}</details>
 <p>Conditional-on-appearance selection excludes DNPs and absent logs. No historical pregame injury/lineup database exists here, and no injury status is inferred from final minutes, box-score absences, rest gaps or early exits. All later low-minute performances remain labels. Team rest comes from earlier team games; player rest comes from earlier appearances. Final archives can contain later scoring corrections, so this is not a reconstruction of every originally published data snapshot.</p></section>
 <section><h2>Artifacts, tests and reproduction</h2><p>Frozen parameters, forecast arrays, exact input/source hashes and selection records are retained for reproduction only. No experiment was registered, activated, deployed or added to prospective shadow collection. This study does not change the earlier minutes-role challenger. All original estimator, contextual research, backtest and frozen-shadow hashes are preserved.</p>
 <p><a href="feature-audit.md">Pregame feature audit</a> · <a href="reproducibility.md">Reproducibility</a> · <a href="minutes-model-comparison.csv">Minutes comparison CSV</a> · <a href="minutes-errors.csv">Per-appearance errors</a> · <a href="minutes-uncertainty.json">Coverage and uncertainty</a> · <a href="milestone-model-comparisons.csv">Milestone comparisons</a> · <a href="results.json">Complete scores, role results and paired intervals</a> · <a href="calibration-results.json">Calibration</a> · <a href="development-minutes-results.json">Minutes development</a> · <a href="development-milestone-diagnostics.json">Milestone development uncertainty</a> · <a href="development-lock.json">Frozen model lock</a> · <a href="test-results.json">Tests</a> · <a href="historical-replay.json">Original replay</a> · <a href="preservation.json">Preservation</a> · <a href="verification.json">Leakage/hash verification</a></p></section>'''
 css='''*{box-sizing:border-box}body{margin:0;background:#f3f7f5;color:#17343a;font:16px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}main{max-width:1250px;margin:auto;padding:40px 30px}header{padding:26px 0}h1{font-size:clamp(30px,4vw,48px);line-height:1.15;margin:12px 0}h2{font-size:25px;line-height:1.3}.eyebrow{letter-spacing:.13em;font-size:12px;font-weight:700;color:#12664d}section{background:white;border:1px solid #cfddd5;border-radius:12px;padding:25px;margin:22px 0}p{max-width:1050px}.warning{background:#fff3da;border:1px solid #dfc78e;padding:18px;border-radius:9px}table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:11px 10px;border-bottom:1px solid #dce6e1;text-align:left;vertical-align:top}th{background:#edf4f0}.table-wrap{overflow:auto;margin:16px 0}img{display:block;max-width:100%;height:auto;margin:20px auto}a{color:#006c50;text-underline-offset:3px}summary{cursor:pointer;padding:14px 0;font-weight:700}details{border-top:1px solid #dce6e1;margin-top:16px}@media(max-width:600px){main{padding:20px 12px}section{padding:16px}body{font-size:15px}}'''
 (OUT/'report.html').write_text('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Courtside — Expected Minutes Research</title><style>'+css+'</style><main>'+body+'</main></html>')
 print('Report and diagnostic exports rendered',flush=True)
if __name__=='__main__':main()
