"""Reproducible, date-ordered NBA milestone probability backtest.

Run: .venv/bin/python backtest.py
No historical prices are manufactured. This evaluates forecasts, not bet ROI.
"""
import argparse
from collections import defaultdict
import csv
from datetime import date, datetime, timezone, timedelta
import gzip
import hashlib
import html
import json
import math
from pathlib import Path
import random

from analytics import normalize
from points import PROP_CATEGORIES, BET365_TARGETS
from recommendations import MODEL_VERSION, posterior_parameters, role_context

ROOT = Path(__file__).resolve().parent
# Declared before evaluating the holdout. These are fixed synthetic contracts,
# not a claim that a sportsbook offered every target for every player.
TARGETS = {
    'PTS':list(range(5,51,5)),
    'REB':sorted(set(PROP_CATEGORIES['REB']['targets']+BET365_TARGETS)),
    'AST':sorted(set(PROP_CATEGORIES['AST']['targets']+BET365_TARGETS)),
    'FG3M':list(range(1,9)), 'PRA':list(range(10,61,5)),
    'PR':list(range(10,51,5)), 'PA':list(range(10,51,5)),
    'RA':list(range(2,25,2)), 'STL':list(range(1,5)),
    'BLK':list(range(1,5)), 'TOV':list(range(1,6)),
}
PRIOR_GRID = (5,10,20,40,80)
MODELS = tuple(f'blend_{weight}' for weight in PRIOR_GRID)+('prior_only','current_only','last_10')
PHASES = ('0–4','5–9','10–19','20–39','40+')


def previous_season(season):
    year=int(season[:4])-1
    if season!=f'{year+1}-{(year+2)%100:02d}':raise ValueError('Invalid season')
    return f'{year}-{(year+1)%100:02d}'


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_season(season, archive=ROOT/'data'/'backtests'):
    """Archive complete raw league inputs, including departed/inactive players."""
    archive=Path(archive);archive.mkdir(parents=True,exist_ok=True)
    path=archive/f'nba_{season}_Regular_Season.json.gz'
    if path.exists():
        with gzip.open(path,'rt') as stream:payload=json.load(stream)
    else:
        cached=ROOT/'.cache'/'backtests'/f'raw_{season}_Regular_Season.json'
        if cached.exists():payload=json.loads(cached.read_text())
        else:
            from nba_api.stats.endpoints import leaguegamelog
            raw=leaguegamelog.LeagueGameLog(player_or_team_abbreviation='P',season=season,
                season_type_all_star='Regular Season',timeout=30).get_normalized_dict()
            payload={'season':season,'seasonType':'Regular Season','source':'NBA Stats LeagueGameLog via nba_api',
                     'fetchedAt':datetime.now(timezone.utc).isoformat(),'rows':raw.get('LeagueGameLog',[])}
        if payload.get('season')!=season or not payload.get('rows'):raise ValueError('Missing or mismatched NBA input')
        temporary=path.with_suffix('.tmp')
        with gzip.open(temporary,'wt') as stream:json.dump(payload,stream,allow_nan=False)
        temporary.replace(path)
    if payload.get('season')!=season or payload.get('seasonType')!='Regular Season':raise ValueError('Wrong NBA season archive')
    players=defaultdict(list)
    for row in payload['rows']:
        if not str(row.get('PLAYER_ID','')).isdigit():raise ValueError('NBA input has no player ID')
        players[str(row['PLAYER_ID'])].append(row)
    logs={player:normalize(rows) for player,rows in players.items()}
    all_games=[game for games in logs.values() for game in games]
    count=len({g['id'] for g in all_games})
    # This experiment uses the three specified, completed 82-game seasons.
    # A partial API response must not silently turn missing histories into rookies.
    if count!=1230:raise ValueError(f'{season}: expected 1230 regular-season games, received {count}')
    info={'season':season,'source':payload['source'],'fetchedAt':payload['fetchedAt'],
          'archive':str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
          'sha256':sha256(path),'rawRows':len(payload['rows']),'appearances':len(all_games),
          'excludedRows':len(payload['rows'])-len(all_games),'players':len(logs),'games':count,
          'firstDate':min(g['date'] for g in all_games),'lastDate':max(g['date'] for g in all_games)}
    return logs,info


def phase(n):
    return PHASES[0 if n<5 else 1 if n<10 else 2 if n<20 else 3 if n<40 else 4]


class Scores:
    def __init__(self):
        self.n=0;self.predicted=0.;self.hits=0;self.brier=0.;self.log_loss=0.
        self.bins=[[0,0.,0] for _ in range(10)]

    def add(self,p,y,brier,loss):
        self.n+=1;self.predicted+=p;self.hits+=y;self.brier+=brier;self.log_loss+=loss
        bucket=self.bins[min(9,int(p*10))]
        bucket[0]+=1;bucket[1]+=p;bucket[2]+=y

    def report(self):
        return {'n':self.n,'brier':self.brier/self.n if self.n else None,
                'logLoss':self.log_loss/self.n if self.n else None,
                'predicted':self.predicted/self.n if self.n else None,'observed':self.hits/self.n if self.n else None,
                'calibration':[{'from':i/10,'to':(i+1)/10,'n':n,'predicted':p/n if n else None,
                                'observed':y/n if n else None} for i,(n,p,y) in enumerate(self.bins)]}


def forecast_probabilities(current_hits,current_n,prior_hits,prior_n,role_changed,recent_hits,recent_n):
    probabilities={}
    for weight in PRIOR_GRID:
        alpha,beta,_=posterior_parameters(current_hits,current_n,prior_hits,prior_n,role_changed,prior_games=weight)
        probabilities[f'blend_{weight}']=alpha/(alpha+beta)
    probabilities.update(prior_only=(prior_hits+.5)/(prior_n+1),
                         current_only=(current_hits+.5)/(current_n+1),
                         last_10=(recent_hits+.5)/(recent_n+1))
    return probabilities


def walk_forward(current_logs, prior_logs, *, progress=None, observer=None):
    """All predictions for one date precede adding any outcomes from that date.

    The cohort requires >=10 prior appearances and >=20 mean minutes in the
    latest 10. Neither today's minutes nor today's stat value selects the cohort.
    """
    timeline=defaultdict(list)
    for player,games in current_logs.items():
        for game in games:timeline[game['date']].append((player,game))
    if not timeline:raise ValueError('Empty evaluation season')
    first=min(timeline)
    if any(g['date']>=first for games in prior_logs.values() for g in games):
        raise ValueError('Prior-season inputs overlap the evaluation dates')
    histories=defaultdict(list)
    prior_counts={}
    for player,games in prior_logs.items():
        unique={g['id']:g for g in games}
        ordered=sorted(unique.values(),key=lambda g:(g['date'],g['id']),reverse=True)
        prior_logs[player]=ordered
        prior_counts[player]={(metric,target):sum(g[metric]>=target for g in ordered)
                              for metric,targets in TARGETS.items() for target in targets}
    current_counts=defaultdict(lambda:defaultdict(int))
    overall={model:Scores() for model in MODELS}
    early={model:Scores() for model in MODELS}
    by_metric={metric:{model:Scores() for model in MODELS} for metric in TARGETS}
    by_phase={label:{model:Scores() for model in MODELS} for label in PHASES}
    by_target={(metric,target):{model:Scores() for model in MODELS} for metric,targets in TARGETS.items() for target in targets}
    evidence={label:Scores() for label in ('Limited','Moderate','Stronger')}
    weekly=defaultdict(lambda:{model:[0.,0] for model in MODELS})
    weekly_early=defaultdict(lambda:{model:[0.,0] for model in MODELS})
    counts={'appearances':0,'evaluatedAppearances':0,'insufficientHistory':0,'lowHistoricalMinutes':0,'duplicateAppearances':0,'noPriorSeason':0}
    seen=set()
    for day_index,day in enumerate(sorted(timeline)):
        pending=[]
        for player,game in sorted(timeline[day],key=lambda item:(item[1]['id'],item[0])):
            identity=(player,game['id'])
            if identity in seen:
                counts['duplicateAppearances']+=1;continue
            seen.add(identity);pending.append((player,game));counts['appearances']+=1
            current=histories[player];prior=prior_logs.get(player,[])
            n,np=len(current),len(prior)
            recent=(current+prior)[:10]
            if n+np<10:counts['insufficientHistory']+=1;continue
            if sum(g['MIN'] for g in recent)/len(recent)<20:
                counts['lowHistoricalMinutes']+=1;continue
            counts['evaluatedAppearances']+=1
            if not np:counts['noPriorSeason']+=1
            role=role_context(current,prior,game['team'])
            current_phase=phase(n)
            day_date=date.fromisoformat(day)
            week=(day_date-timedelta(days=day_date.weekday())).isoformat()
            _,_,strength=posterior_parameters(0,n,0,np,role['roleChanged'])
            label=('Limited' if n<5 or n+strength<20 or (role['roleChanged'] and n<10)
                   else 'Stronger' if n>=20 and n+strength>=40 and not role['roleChanged'] else 'Moderate')
            for metric,targets in TARGETS.items():
                for target in targets:
                    key=(metric,target)
                    current_hits=current_counts[player][key]
                    prior_hits=prior_counts.get(player,{}).get(key,0)
                    recent_hits=sum(g[metric]>=target for g in recent)
                    probabilities=forecast_probabilities(current_hits,n,prior_hits,np,role['roleChanged'],recent_hits,len(recent))
                    y=int(game[metric]>=target)
                    if observer:observer({'player':player,'gameId':game['id'],'date':day,'metric':metric,'target':target,'currentN':n,'priorN':np,'probabilities':probabilities,'outcome':y})
                    for model,p in probabilities.items():
                        brier=(p-y)**2;loss=-math.log(max(1e-15,p if y else 1-p))
                        overall[model].add(p,y,brier,loss)
                        by_metric[metric][model].add(p,y,brier,loss)
                        by_phase[current_phase][model].add(p,y,brier,loss)
                        by_target[key][model].add(p,y,brier,loss)
                        if n<20:
                            early[model].add(p,y,brier,loss)
                            weekly_early[week][model][0]+=brier;weekly_early[week][model][1]+=1
                        if model=='blend_20':evidence[label].add(p,y,brier,loss)
                        weekly[week][model][0]+=brier;weekly[week][model][1]+=1
        # Only now can this date's final results enter a later forecast.
        for player,game in pending:
            histories[player].insert(0,game)
            for metric,targets in TARGETS.items():
                for target in targets:current_counts[player][(metric,target)]+=game[metric]>=target
        if progress and day_index%20==0:progress(day,counts.copy())
    return {'counts':counts,'firstDate':first,'lastDate':max(timeline),
            'overall':{m:s.report() for m,s in overall.items()},'first20':{m:s.report() for m,s in early.items()},
            'byMetric':{metric:{m:s.report() for m,s in scores.items()} for metric,scores in by_metric.items()},
            'byPhase':{label:{m:s.report() for m,s in scores.items()} for label,scores in by_phase.items()},
            'byTarget':{f'{metric}:{target}':{m:s.report() for m,s in scores.items()} for (metric,target),scores in by_target.items()},
            'byEvidence':{label:s.report() for label,s in evidence.items()},'weekly':dict(weekly),'weeklyFirst20':dict(weekly_early)}


def select_model(development):
    """Lock the choice on development first-20 Brier before looking at holdout."""
    candidates=[f'blend_{weight}' for weight in PRIOR_GRID]
    if any(not development['first20'][m]['n'] for m in candidates):raise ValueError('No development observations')
    return min(candidates,key=lambda m:(development['first20'][m]['brier'],PRIOR_GRID.index(int(m.split('_')[1]))))


def paired_week_bootstrap(result,a,b,repetitions=1000,seed=20261022,scope='overall'):
    """Approximate paired uncertainty; all nested targets/players in a week stay together."""
    if scope not in ('overall','first20'):raise ValueError('Unknown score scope')
    weeks=list(result['weeklyFirst20' if scope=='first20' else 'weekly'].values())
    if len(weeks)<2:return None
    rng=random.Random(seed);deltas=[]
    for _ in range(repetitions):
        picked=rng.choices(weeks,k=len(weeks))
        numerator=sum(week[a][0]-week[b][0] for week in picked)
        denominator=sum(week[a][1] for week in picked)
        if denominator:deltas.append(numerator/denominator)
    deltas.sort()
    return {'difference':result[scope][a]['brier']-result[scope][b]['brier'],
            'lower':deltas[int(.025*len(deltas))],'upper':deltas[min(len(deltas)-1,int(.975*len(deltas)))],
            'blocks':len(weeks),'repetitions':repetitions,'seed':seed,'unit':'calendar week','scope':scope}


def write_report(report, destination):
    destination=Path(destination);destination.mkdir(parents=True,exist_ok=True)
    (destination/'results.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    with (destination/'scores.csv').open('w',newline='') as stream:
        writer=csv.writer(stream);writer.writerow(['dataset','group','model','forecasts','brier','log_loss','mean_predicted','observed'])
        for dataset in ('development','holdout'):
            result=report[dataset]
            groups={'Overall':result['overall'],'First 20':result['first20'],**result['byMetric'],**{'Appearances '+k:v for k,v in result['byPhase'].items()}}
            for group,models in groups.items():
                for model,s in models.items():writer.writerow([dataset,group,model,s['n'],s['brier'],s['logLoss'],s['predicted'],s['observed']])
    rendered=render_html(report)
    (destination/'report.html').write_text(rendered)
    (ROOT/'web'/'backtest.html').write_text(rendered)


def render_html(report):
    esc=html.escape
    def number(value,places=4):return '—' if value is None else f'{value:,.{places}f}'
    def percent(value):return '—' if value is None else f'{100*value:.1f}%'
    chosen=report['selectedModel'];holdout=report['holdout'];active='blend_20'
    labels={**{f'blend_{w}':f'Blend · {w}-game prior' for w in PRIOR_GRID},'prior_only':'Last season only','current_only':'Current season only','last_10':'Last 10 appearances'}
    def score_table(scores):
        rows=[]
        for model in MODELS:
            s=scores[model]
            badge=(' <small>LIVE SETTING</small>' if model==active else '')+(' <small>DEV SELECTED</small>' if model==chosen else '')
            rows.append(f'<tr><th>{labels[model]}{badge}</th><td>{s["n"]:,}</td><td>{number(s["brier"])}</td><td>{number(s["logLoss"])}</td><td>{percent(s["predicted"])}</td><td>{percent(s["observed"])}</td></tr>')
        return '<div class="scroll"><table><thead><tr><th>Model</th><th>Forecasts</th><th>Brier ↓</th><th>Log loss ↓</th><th>Mean estimate</th><th>Actual hits</th></tr></thead><tbody>'+''.join(rows)+'</tbody></table></div>'
    categories=''.join(f'<tr><th>{esc(PROP_CATEGORIES[metric]["label"])}</th><td>{scores[active]["n"]:,}</td><td>{number(scores[active]["brier"])}</td><td>{number(scores[chosen]["brier"])}</td><td>{number(scores["prior_only"]["brier"])}</td><td>{number(scores["current_only"]["brier"])}</td><td>{number(scores["last_10"]["brier"])}</td></tr>' for metric,scores in holdout['byMetric'].items())
    phases=''.join(f'<tr><th>{esc(label)} earlier appearances</th><td>{scores[active]["n"]:,}</td><td>{number(scores[active]["brier"])}</td><td>{number(scores[chosen]["brier"])}</td><td>{number(scores["prior_only"]["brier"])}</td><td>{number(scores["current_only"]["brier"])}</td><td>{number(scores["last_10"]["brier"])}</td></tr>' for label,scores in holdout['byPhase'].items())
    columns='<thead><tr><th>Group</th><th>Forecasts</th><th>Live blend</th><th>Dev selected</th><th>Last season</th><th>Current season</th><th>Last 10</th></tr></thead>'
    calibration=''.join(f'<tr><th>{i*10}–{(i+1)*10}%</th><td>{bucket["n"]:,}</td><td>{percent(bucket["predicted"])}</td><td>{percent(bucket["observed"])}</td><td>{number(100*(bucket["predicted"]-bucket["observed"]),1) if bucket["n"] else "—"} pp</td></tr>' for i,bucket in enumerate(holdout['overall'][active]['calibration']))
    comparisons=''.join(f'<li>{esc(name)}: Brier difference <b>{number(result["difference"],5)}</b>, approximate 95% week-block interval {number(result["lower"],5)} to {number(result["upper"],5)}.</li>' for name,result in report['comparisons'].items() if result)
    data_rows=''.join(f'<tr><th>{esc(info["season"])}</th><td>{info["games"]:,}</td><td>{info["players"]:,}</td><td>{info["appearances"]:,}</td><td>{esc(info["firstDate"])} → {esc(info["lastDate"])}</td></tr>' for info in report['inputs'])
    count=holdout['counts'];status=report['conclusion']
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Courtside · Backtest results</title><style>
    :root{{color-scheme:light}}*{{box-sizing:border-box}}body{{margin:0;background:#f0f4f4;color:#182f36;font:15px/1.6 system-ui,sans-serif}}header{{background:#142a31;color:white;padding:20px max(24px,calc((100% - 1160px)/2));display:flex;justify-content:space-between;gap:20px}}header a{{color:#a7e8cc}}main{{max-width:1160px;margin:32px auto;padding:0 20px 60px}}h1{{font-size:32px;line-height:1.2;margin:8px 0 12px}}h2{{font-size:21px;margin:0 0 14px}}h3{{font-size:16px}}.eyebrow{{font-size:11px;letter-spacing:1.5px;font-weight:700;color:#137257}}.lead{{max-width:950px;color:#516972}}section{{background:white;border:1px solid #d5e0e2;border-radius:10px;padding:24px;margin:20px 0}}.outcome{{border-left:4px solid #137257;background:#eff8f3}}.metrics{{display:flex;gap:36px;flex-wrap:wrap;margin:20px 0}}.metrics strong{{display:block;font-size:27px}}.metrics span,small{{font-size:11px;color:#607882}}table{{border-collapse:collapse;width:100%;font-size:12px;white-space:nowrap}}th,td{{padding:11px 12px;border-bottom:1px solid #e0e8eb;text-align:right;font-variant-numeric:tabular-nums}}th:first-child{{text-align:left}}thead{{color:#56717a;background:#f5f8f8}}th small{{display:inline-block;margin-left:7px;background:#e5f2eb;color:#14694a;padding:2px 5px;border-radius:3px;font-size:9px}}.scroll{{overflow:auto}}p,li{{color:#526a73}}li{{margin:7px 0}}a{{color:#087653}}details{{margin:14px 0}}summary{{cursor:pointer;font-weight:600}}code{{font-size:12px}}.note{{font-size:12px}}@media(max-width:650px){{main{{margin:20px auto;padding:0 12px}}section{{padding:16px}}h1{{font-size:27px}}}}
    </style></head><body><header><b>COURTSIDE · MODEL VALIDATION</b><a href="/">← Bet builder</a></header><main><div class="eyebrow">WALK-FORWARD · {esc(report['holdoutSeason'])} HOLDOUT</div><h1>Does the season blend hold up?</h1><p class="lead">Each game was forecast using earlier game dates only. Prior weights were compared on {esc(report['developmentSeason'])}; that choice was locked before evaluating {esc(report['holdoutSeason'])}. The live 20-game setting is shown alongside it.</p><section class="outcome"><h2>{esc(status)}</h2><p>{esc(report['interpretation'])}</p><div class="metrics"><div><strong>{count['evaluatedAppearances']:,}</strong><span>HELD-OUT PLAYER APPEARANCES</span></div><div><strong>{holdout['overall'][active]['n']:,}</strong><span>NESTED MILESTONE FORECASTS</span></div><div><strong>{number(holdout['overall'][active]['brier'])}</strong><span>LIVE SETTING · BRIER SCORE</span></div></div><p class="note">Forecasts are correlated across targets, players and games. They are not this many independent bets. Historical sportsbook prices were not available in these inputs, so no profit, ROI, value-ranking or parlay profitability claim is made.</p></section><section><h2>Held-out season · all appearances in the test cohort</h2><p>Lower Brier and log loss are better. Brier measures squared probability error; calibration is checked separately below.</p>{score_table(holdout['overall'])}<h3>First 20 appearances · the early-season objective</h3>{score_table(holdout['first20'])}</section><section><h2>Where does it help?</h2><p>Brier scores by stat and by the number of appearances already known before tip-off.</p><div class="scroll"><table>{columns}<tbody>{categories}</tbody></table></div><h3>Season progress</h3><div class="scroll"><table>{columns}<tbody>{phases}</tbody></table></div></section><section><h2>Calibration · live 20-game setting</h2><p>An 80% estimate should hit about 80% of the time over comparable cases. Positive gaps below mean overprediction.</p><div class="scroll"><table><thead><tr><th>Estimated range</th><th>Forecasts</th><th>Mean estimate</th><th>Actual hit rate</th><th>Estimate − actual</th></tr></thead><tbody>{calibration}</tbody></table></div><p class="note">These are grouped descriptive results for the fixed test targets, not a calibrated probability guarantee for an individual player or a set of offered bets.</p></section><section><h2>Comparison uncertainty</h2><p>Paired differences below zero favor the first model. Weeks are resampled together to retain dependence between nested targets and same-week games. This approximate interval does not cover every source of selection or model uncertainty.</p><ul>{comparisons}</ul></section><section><h2>Method and input audit</h2><div class="scroll"><table><thead><tr><th>NBA season</th><th>Games</th><th>Players</th><th>Appearances</th><th>Dates</th></tr></thead><tbody>{data_rows}</tbody></table></div><ul><li>The universe is the complete NBA league logs, including players who later left the league. DNPs are excluded: estimates are conditional on playing.</li><li>The test cohort requires 10 earlier appearances across the two seasons and at least 20 average minutes in the last 10. This is a pregame proxy for prop players; today's minutes and result never select the cohort. {count['insufficientHistory']:,} appearances lacked history and {count['lowHistoricalMinutes']:,} were below that minutes screen.</li><li>All {sum(map(len,TARGETS.values()))} fixed milestones span all 11 stats and the FanDuel/bet365 rebound and assist grids. They are hypothetical contracts, not an archive of offered markets. Rare and near-certain targets can affect aggregate scores; per-stat and per-target results are saved.</li><li>Shared production posterior and team/minutes rules are used. No current or future game statistics enter a forecast. Same-date results are added only after all that date's forecasts. Team identity is treated as known before the game.</li><li>Selection uses first-20 development Brier across the preset 5/10/20/40/80 prior grid. Selected: <b>{esc(labels[chosen])}</b>. The live setting remains 20. There was no holdout retuning or automatic deployment.</li><li>NBA inputs are final statistics retrieved now; historical stat corrections and pregame injury/roster snapshots are not reconstructed. This is one development season and one held-out season, not repeated independent validation.</li><li>Baselines use smoothed last-season hits, smoothed current-season hits, or the last 10 earlier appearances. No historical odds, payout simulations, boosts, vig or SGP correlation are inferred.</li></ul><details><summary>Reproduce and inspect</summary><p><code>.venv/bin/python backtest.py</code></p><p class="note">Report: reports/backtest-{esc(report['holdoutSeason'])}/results.json and scores.csv. Immutable compressed inputs are in data/backtests; SHA-256 hashes, source timestamps, source code hashes and all settings are in results.json.</p><p class="note">Model: {esc(report['modelVersion'])}. Generated {esc(report['generatedAt'])}.</p></details><p class="note">Method references: <a href="https://scikit-learn.org/stable/modules/calibration.html">Probability calibration and scoring rules</a> · <a href="https://scikit-learn.org/stable/modules/cross_validation.html#time-series-split">Time-ordered validation</a> · <a href="https://github.com/swar/nba_api">NBA API source</a>.</p></section></main></body></html>'''


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--development-season',default='2024-25')
    parser.add_argument('--holdout-season',default='2025-26')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if previous_season(args.holdout_season)!=args.development_season:raise ValueError('Use consecutive development and holdout seasons')
    seasons=(previous_season(args.development_season),args.development_season,args.holdout_season)
    logs={};inputs=[]
    for season in seasons:
        logs[season],info=load_season(season);inputs.append(info)
        print(f'NBA {season}: {info["games"]} games / {info["appearances"]} appearances',flush=True)
    def progress(day,counts):print(f'  {day}: {counts["evaluatedAppearances"]:,} evaluated appearances',flush=True)
    print('Development walk-forward',flush=True)
    development=walk_forward(logs[args.development_season],logs[seasons[0]],progress=progress)
    selected=select_model(development)
    print(f'Locked development selection: {selected}',flush=True)
    print('Held-out walk-forward (no retuning)',flush=True)
    holdout=walk_forward(logs[args.holdout_season],logs[args.development_season],progress=progress)
    comparisons={f'Live blend vs {baseline}':paired_week_bootstrap(holdout,'blend_20',baseline) for baseline in ('prior_only','current_only','last_10')}
    comparisons['Development-selected vs live blend']=paired_week_bootstrap(holdout,selected,'blend_20')
    comparisons['Development-selected vs live blend · first 20']=paired_week_bootstrap(holdout,selected,'blend_20',scope='first20')
    live=holdout['overall']['blend_20'];best_baseline=min(('prior_only','current_only','last_10'),key=lambda m:holdout['overall'][m]['brier'])
    better=live['brier']<holdout['overall'][best_baseline]['brier']
    conclusion='The blend improves on the simple baselines' if better else 'The current blend needs more work'
    early_difference=comparisons['Development-selected vs live blend · first 20']
    uncertain=early_difference['lower']<=0<=early_difference['upper']
    interpretation=(f'On this held-out cohort, the live blend’s overall Brier is {live["brier"]:.4f}; the best simple baseline ({best_baseline.replace("_"," ")}) is {holdout["overall"][best_baseline]["brier"]:.4f}. '
                    f'Development selected {selected.replace("blend_", "a ")}-game prior. '
                    +('Its early-season advantage over 20 is small and uncertain in the week-block comparison. ' if uncertain else 'The early-season comparison is detailed below. ')
                    +'The live setting remains 20. Profitability remains untested without historical prices.')
    report={'schemaVersion':1,'modelVersion':MODEL_VERSION,'generatedAt':datetime.now(timezone.utc).isoformat(),
            'developmentSeason':args.development_season,'holdoutSeason':args.holdout_season,'selectedModel':selected,
            'conclusion':conclusion,'interpretation':interpretation,'inputs':inputs,
            'codeHashes':{name:sha256(ROOT/name) for name in ('backtest.py','recommendations.py','analytics.py')},
            'settings':{'targets':TARGETS,'priorGrid':PRIOR_GRID,'changedRolePrior':5,'minimumHistory':10,'minimumRecentMinutes':20,
                        'selectionObjective':'development first-20 appearance Brier','chronology':'strictly earlier dates',
                        'profitabilityTested':False,'historicalOfferedMarketsKnown':False},
            'development':development,'holdout':holdout,'comparisons':comparisons}
    output=args.output or ROOT/'reports'/f'backtest-{args.holdout_season}'
    write_report(report,output)
    print(conclusion,flush=True);print(interpretation,flush=True);print('Report: '+str(output/'report.html'),flush=True)


if __name__=='__main__':main()
