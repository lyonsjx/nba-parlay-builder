"""Offline chronological role-detection evaluation; no deployment or fitting.

Historical team information is last-observed before the forecast, not the team
from the target box score. Future windows are labels only, never detector inputs.
"""
from collections import Counter,defaultdict
from datetime import date,timedelta,datetime,timezone
from pathlib import Path
import argparse,gzip,hashlib,json,math,sys,time
import numpy as np
from role_detection import detect,clean,POLICY,POLICY_SHA,VERSION,cusum
from recommendations import role_context,posterior_parameters
from backtest import TARGETS
from joint_evaluation import score,paired_interval
from challenger_evaluation import components,grouped_interval
from model_disagreement import contrast
ROOT=Path(__file__).resolve().parent;SEED=20261025
PROTOCOL={'version':'role-study-v2','policySha256':POLICY_SHA,'seed':SEED,
 'developmentSeason':'2024-25','evaluationSeason':'2025-26','tuning':'Domain effect thresholds fixed. V1 retained as an exploratory stress test; v2 adds a nominal 82-look alpha budget after excessive stationary-simulation alerts. Neither historical season was used to choose the budget; both were already inspected and remain reused benchmarks.',
 'information':'All same-date observations excluded; team assignment uses latest earlier appearance only. No target team/lineup/injury input.',
 'baseline':'Unchanged Bayesian posterior and role_context, using the same causal last-observed team for this separate benchmark.',
 'metrics':['PTS','REB','AST','FG3M'],'primaryBand':[.7,.9],
 'forwardWindows':[10,20],'materialMinutes':{'absolute':5,'relative':.2,'halvesAbsolute':3},
 'stableMinutesProxy':{'forwardN':20,'absoluteMeanDeltaMax':2.5,'halvesAbsoluteMax':3},
 'limitations':'Corrected retrospective archives and conditional positive-minute appearances, not as-observed pregame forecasts. Future-window labels are noisy proxies, not permanent-role ground truth.',
 'probabilityAdjustments':False,'shadowChanges':False}


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,value):Path(path).write_text(json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n')
def read_season(season):
    p=ROOT/f'data/backtests/nba_{season}_Regular_Season.json.gz'
    if not p.is_file():raise ValueError('Offline archive required; no network fallback')
    with gzip.open(p,'rt') as f:d=json.load(f)
    if d['season']!=season or d['seasonType']!='Regular Season':raise ValueError('Wrong archive')
    players=defaultdict(list);seen=set();excluded=0
    for r in d['rows']:
        try:
            pid=str(r['PLAYER_ID']);gid=str(r['GAME_ID']);day=r['GAME_DATE'][:10];date.fromisoformat(day)
            if not pid.isdigit() or (pid,gid) in seen:raise ValueError('Duplicate/invalid identity')
            seen.add((pid,gid));minutes=float(r['MIN'])
            if not 0<minutes<=80:excluded+=1;continue
            game={'id':gid,'date':day,'team':r['TEAM_ABBREVIATION'],'MIN':minutes}
            for k in ('FGA','FG3A','PTS','REB','AST','FG3M'):
                v=r.get(k)
                if not isinstance(v,(int,float)) or not math.isfinite(v) or v<0:raise ValueError('Missing/invalid observed count')
                game[k]=float(v)
            players[pid].append(game)
        except (KeyError,TypeError) as e:raise ValueError('Malformed archive') from e
    for rows in players.values():rows.sort(key=lambda g:(g['date'],g['id']))
    return players,{'season':season,'path':str(p.relative_to(ROOT)),'sha256':sha(p),'fetchedAt':d['fetchedAt'],
                   'players':len(players),'appearances':sum(map(len,players.values())),'excludedNonappearances':excluded,
                   'startingHistory':False,'reboundChances':False,'potentialAssists':False}


def old_flag(current,prior,team):return bool(role_context(current,prior,team)['roleChanged'])
def classical(current,prior):
    a=current[:5];b=prior
    if len(a)<3 or len(b)<3:return False
    delta=np.mean([g['MIN'] for g in a])-np.mean([g['MIN'] for g in b]);base=np.mean([g['MIN'] for g in b])
    return abs(delta)>=5 and abs(delta)>=.2*base


def future_label(past,future):
    if len(past)<20 or len(future)<10:return None
    ref=np.mean([g['MIN'] for g in past[:20]]);f=[g['MIN'] for g in future]
    delta=float(np.mean(f[:10])-ref)
    shift=abs(delta)>=5 and abs(delta)>=.2*ref and all((np.mean(f[k:k+5])-ref)*delta>0 and abs(np.mean(f[k:k+5])-ref)>=3 for k in (0,5))
    stable=len(f)>=20 and abs(np.mean(f[:20])-ref)<2.5 and all(abs(np.mean(f[k:k+10])-ref)<3 for k in (0,10))
    return {'minutesShift':bool(shift),'stableProxy':bool(stable),'future10Delta':delta,
            'future20Delta':float(np.mean(f[:20])-ref) if len(f)>=20 else None}


def historical(season,prior,current):
    rows=[];forecasts=[];quality=Counter();episodes=[]
    for pid,gs in sorted(current.items()):
        old=sorted(prior.get(pid,[]),key=lambda g:(g['date'],g['id']),reverse=True);hist=[]
        counts=Counter();oldcounts={(m,t):sum(g[m]>=t for g in old) for m in PROTOCOL['metrics'] for t in TARGETS[m]}
        player_rows=[]
        for i,g in enumerate(gs):
            day=g['date'];past=[h for h in hist if h['date']<day];prev=[h for h in old if h['date']<day];history=sorted(past+prev,key=lambda h:(h['date'],h['id']),reverse=True)
            if not history:quality['noEarlierTeam']+=1;hist.insert(0,g);continue
            known_team=history[0]['team'] # target team deliberately never read
            r=detect(past,prev,day,known_team);baseline=old_flag(past,prev,known_team)
            label=future_label(history,gs[i:i+20])
            newest=[h for h in history[:10]];min_eligible=len(history)>=10 and np.mean([h['MIN'] for h in newest])>=20
            state=r['state'];flag=state in ('possible','sustained');sustained=state=='sustained'
            # Independent simple CUSUM challenger, fixed before either season.
            run=[]
            for h in history:
                if h['team']!=known_team:break
                run.append(h)
            cs=False
            if len(run)>=30 and len(past)>=10:
                a=[h['MIN'] for h in run[:10]];b=[h['MIN'] for h in run[10:30]]
                c=cusum(a,b,3);delta=float(np.median(a)-np.median(b));cs=c['changed'] and abs(delta)>=5 and abs(delta)>=.2*max(1,float(np.median(b)))
            identity=f'{season}:{pid}:{g["id"]}'
            rec={'id':identity,'date':day,'players':[pid],'games':[g['id']],'playerId':pid,'gameId':g['id'],'season':season,
                 'cutoff':'before-date:'+day,'knownTeam':known_team,'historyThrough':history[0]['date'],
                 'state':state,'newFlag':flag,'sustainedFlag':sustained,'oldFlag':baseline,'cusumFlag':bool(cs),
                 'rawHistory':len(history),'newOnly':flag and not baseline,'label':label,'currentN':len(past),
                 'minutesCV':r['minutes']['last10CV'],'changePoint':r['changePoint'],
                 'signals':[{k:v for k,v in s.items() if k in ('channel','window','difference','adjustedP','cliff','persistence')} for s in r['signals']]}
            rows.append(rec);player_rows.append((i,rec))
            if min_eligible:
                # Recalculate only the unchanged baseline; this is a distinct
                # causal benchmark, never a rewrite of original backtests.
                for metric in PROTOCOL['metrics']:
                    ps=[]
                    for target in TARGETS[metric]:
                        ch=sum(h[metric]>=target for h in past)
                        a,b,_=posterior_parameters(ch,len(past),oldcounts.get((metric,target),0),len(prev),baseline)
                        ps.append(a/(a+b))
                    j=min(range(len(ps)),key=lambda j:(abs(ps[j]-.8),TARGETS[metric][j]));threshold=TARGETS[metric][j];p=ps[j]
                    future=gs[i:i+20];previous=history[:20]
                    shift10=(sum(h[metric]>=threshold for h in future[:10])/10-sum(h[metric]>=threshold for h in previous)/20) if len(future)>=10 and len(previous)>=20 else None
                    shift20=(sum(h[metric]>=threshold for h in future[:20])/20-sum(h[metric]>=threshold for h in previous)/20) if len(future)>=20 and len(previous)>=20 else None
                    forecasts.append({**{k:rec[k] for k in ('id','date','players','games','state','newFlag','sustainedFlag','oldFlag','newOnly','currentN')},
                        'id':identity+':'+metric,'category':metric,'threshold':threshold,'p':p,'outcome':int(g[metric]>=threshold),
                        'future10HitChange':shift10,'future20HitChange':shift20})
            hist.insert(0,g)
        # Proxy episodes separated by 20 appearances to reduce repeated counts.
        # Confirmation is hindsight; delay is expressed in appearances/dates.
        last_episode=-100
        by_index=dict(player_rows)
        for i,r in player_rows:
            if not (r['label'] or {}).get('minutesShift') or i-last_episode<20:continue
            last_episode=i
            e={'playerId':pid,'gameId':r['gameId'],'date':r['date'],'proxyEpisodeStart':i,'forwardConfirmationAppearances':10,'methods':{}}
            for name,field in [('currentBayesian','oldFlag'),('rollingMonitor','newFlag'),('sustainedMonitor','sustainedFlag'),('cusum','cusumFlag')]:
                at=next((j for j in range(i,min(len(gs),i+16)) if by_index.get(j,{}).get(field)),None)
                preexisting=any(by_index.get(j,{}).get(field) for j in range(max(0,i-3),i))
                e['methods'][name]={'delay':at-i if at is not None else None,'preexisting':preexisting,
                                  'calendarDays':(date.fromisoformat(gs[at]['date'])-date.fromisoformat(gs[i]['date'])).days if at is not None else None}
            episodes.append(e)
    return rows,forecasts,episodes,dict(quality)


def summarize(rows,forecasts,episodes):
    labels=components(rows);quality={'appearances':len(rows),'players':len({r['playerId'] for r in rows}),
      'dates':len({r['date'] for r in rows}),'states':dict(Counter(r['state'] for r in rows)),'overlapComponents':len(set(labels))}
    methods={}
    for name,field in [('currentBayesian','oldFlag'),('rollingMonitor','newFlag'),('sustainedMonitor','sustainedFlag'),('cusum','cusumFlag')]:
        tagged=[r for r in rows if r[field]];stable=[r for r in rows if r['label'] and r['label']['stableProxy']];shift=[r for r in rows if r['label'] and r['label']['minutesShift']]
        delays=[e['methods'][name]['delay'] for e in episodes if e['methods'][name]['delay'] is not None]
        fresh_delays=[e['methods'][name]['delay'] for e in episodes if not e['methods'][name]['preexisting'] and e['methods'][name]['delay'] is not None]
        methods[name]={'flagged':len(tagged),'flagFraction':len(tagged)/len(rows) if rows else None,
          'stableProxyN':len(stable),'stableProxyFlagRate':sum(r[field] for r in stable)/len(stable) if stable else None,
          'forwardShiftProxyN':len(shift),'shiftProxyFlagRate':sum(r[field] for r in shift)/len(shift) if shift else None,
          'episodes':len(episodes),'episodesAlreadyFlagged':sum(e['methods'][name]['preexisting'] for e in episodes),
          'episodesDetectedWithin15':len(delays),'medianDelayAppearances':float(np.median(delays)) if delays else None,
          'nonPreexistingDetected':len(fresh_delays),'nonPreexistingMedianDelay':float(np.median(fresh_delays)) if fresh_delays else None,
          'delayDefinition':'From hindsight forward-window proxy onset; preexisting and missed/censored cases shown separately. Not known true role-change dates.'}
    evaluation={}
    for metric in PROTOCOL['metrics']:
        rs=[r for r in forecasts if r['category']==metric and .7<=r['p']<.9];groups={}
        for name,selected in [('all',rs),('neither',[r for r in rs if not r['newFlag'] and not r['oldFlag']]),
               ('newOnly',[r for r in rs if r['newFlag'] and not r['oldFlag']]),('oldOnly',[r for r in rs if r['oldFlag'] and not r['newFlag']]),
               ('both',[r for r in rs if r['oldFlag'] and r['newFlag']]),('sustained',[r for r in rs if r['sustainedFlag']])]:
            p=[r['p'] for r in selected];y=[r['outcome'] for r in selected];s=score(p,y)
            deltas={str(w):[r[f'future{w}HitChange'] for r in selected if r[f'future{w}HitChange'] is not None] for w in (10,20)}
            groups[name]={'n':len(selected),'baselineScores':s,'dates':len({r['date'] for r in selected}),
               'futureHitChanges':{w:{'n':len(ds),'meanAbsolute':float(np.mean(np.abs(ds))) if ds else None,
                    'material20ppFraction':float(np.mean(np.abs(ds)>=.2)) if ds else None,
                    'signedMean':float(np.mean(ds)) if ds else None} for w,ds in deltas.items()}}
        # Within old-flag=False and 5pp baseline strata, do new flags identify
        # additional future movement? Counts select weights before labels.
        eligible=[r for r in rs if not r['oldFlag'] and r['future20HitChange'] is not None]
        strata=[]
        for lo in (.7,.75,.8,.85):
            a=[r for r in eligible if lo<=r['p']<lo+.05 and r['newFlag']];b=[r for r in eligible if lo<=r['p']<lo+.05 and not r['newFlag']]
            if min(len(a),len(b))<10:continue
            strata.append({'baselineFrom':lo,'flaggedN':len(a),'unflaggedN':len(b),'weight':min(len(a),len(b)),
                'absoluteFuture20Difference':float(np.mean([abs(r['future20HitChange']) for r in a])-np.mean([abs(r['future20HitChange']) for r in b]))})
        groups['incrementalBeyondExisting']={'strata':strata,'weightedAbsoluteFuture20Difference':sum(s['weight']*s['absoluteFuture20Difference'] for s in strata)/sum(s['weight'] for s in strata) if strata else None,
            'interpretation':'Positive means more later realized hit-rate movement among newly flagged cases within old=False and fixed baseline bands; exploratory association, not probability-model improvement.'}
        if eligible:
            labs=components(eligible);vals=np.array([abs(r['future20HitChange']) for r in eligible]);h=np.array([r['newFlag'] for r in eligible]);l=~h
            groups['incrementalBeyondExisting']['rawUncertainty']={'strict':contrast(eligible,vals,h,l,labs),
                'temporalSensitivity':contrast(eligible,vals,h,l,labs,True),
                'note':'Raw old=False contrast; adjustment strata above differ. Overlapping 20-appearance labels and repeated players invalidate IID intervals; temporal sensitivity is approximate.'}
        # Grouped uncertainty for baseline signed error on the full identical
        # cohort. No IID independence claim for overlapping future windows.
        if rs:
            lab=components(rs);delta=np.array([r['p']-r['outcome'] for r in rs])
            groups['calibrationUncertainty']={'strict':grouped_interval(delta,lab),
              'twoWeekSensitivity':paired_interval([r['date'] for r in rs],delta,repetitions=1000,block_weeks=2,seed=SEED)}
        evaluation[metric]=groups
    return {'quality':quality,'methods':methods,'milestones':evaluation}


def simulations(seed=SEED,correlation=.3,scenarios=None):
    rng=np.random.default_rng(seed);result={}
    scenarios=scenarios or ('stationary','one_unusual_game','minutes_up','minutes_down','gradual_minutes','usage_only')
    for scenario in scenarios:
        N=200 if scenario=='stationary' else 100;records=[]
        for i in range(N):
            noise=[];x=0.
            for t in range(80):x=correlation*x+rng.normal(0,3.5);noise.append(x)
            m=30+np.array(noise);fga=np.maximum(0,rng.poisson(14,80));threes=np.maximum(0,rng.poisson(5,80))
            if scenario=='one_unusual_game':m[40]=min(55,m[40]+18)
            if scenario=='minutes_up':m[40:]+=8
            if scenario=='minutes_down':m[40:]-=8
            if scenario=='gradual_minutes':m[40:]+=np.minimum(8,np.arange(40)*.8)
            if scenario=='usage_only':fga[40:]+=5;threes[40:]+=3
            m=np.clip(m,5,55);rows=[];flags={k:[] for k in ('rollingMonitor','sustainedMonitor','cusum','currentBayesian')}
            for t in range(80):
                day=(date(2024,10,1)+timedelta(days=t)).isoformat();past=list(reversed(rows));prior=[{'id':'p'+str(j),'date':(date(2024,4,1)+timedelta(days=j)).isoformat(),'team':'BOS','MIN':30.,'FGA':14.,'FG3A':5.} for j in range(30)]
                if t>=30:
                    d=detect(past,prior,day,'BOS');flags['rollingMonitor'].append((t,d['state'] in ('possible','sustained')));flags['sustainedMonitor'].append((t,d['state']=='sustained'))
                    a=[g['MIN'] for g in past[:10]];b=[g['MIN'] for g in past[10:30]];delta=np.median(a)-np.median(b)
                    flags['cusum'].append((t,bool(cusum(a,b,3)['changed'] and abs(delta)>=5 and abs(delta)>=.2*np.median(b))))
                    flags['currentBayesian'].append((t,classical(past,prior)))
                rows.append({'id':str(t),'date':day,'team':'BOS','MIN':float(m[t]),'FGA':int(fga[t]),'FG3A':int(threes[t])})
            record={}
            for method,values in flags.items():
                valid=[v for t,v in values];after=[t for t,v in values if v and t>40]
                record[method]={'falseLooks':sum(valid) if scenario in ('stationary','one_unusual_game') else None,'looks':len(valid),
                    'anyAlarm':any(valid),'delay':min(after)-40 if after and scenario not in ('stationary','one_unusual_game') else None,'preexisting':any(v for t,v in values if t<=40)}
            records.append(record)
        summary={}
        for method in records[0]:
            vals=[r[method] for r in records];ds=[v['delay'] for v in vals if v['delay'] is not None]
            alarm=sum(v['anyAlarm'] for v in vals);p=alarm/N;z=1.96;den=1+z*z/N;center=(p+z*z/(2*N))/den;half=z*math.sqrt(p*(1-p)/N+z*z/(4*N*N))/den
            summary[method]={'trajectories':N,'anyAlarmFraction':p,'trajectoryWilson95':[center-half,center+half],
               'perLookAlarmFraction':sum(v['falseLooks'] for v in vals)/(N*50) if scenario in ('stationary','one_unusual_game') else None,
               'detectedAfterShift':len(ds),'medianDelayAppearances':float(np.median(ds)) if ds else None,'p90Delay':float(np.quantile(ds,.9)) if ds else None,
               'preexistingAlarms':sum(v['preexisting'] for v in vals),'missedByWindow':N-len(ds) if scenario not in ('stationary','one_unusual_game') else None}
        result[scenario]=summary
    return {'seed':seed,'correlation':correlation,'scenarios':result,'design':'Independent 80-appearance player trajectories, 30-appearance warmup and 50 evaluated pregame looks; AR(1) minutes noise SD innovations 3.5, bounded 5–55; Poisson attempts; known interventions from appearance index 40. Delay counts completed post-change appearances before next pregame detection.','limits':'Stylized simulations, not league-calibrated error guarantees. Wilson interval unit is trajectory, not individual look. No delay is defined for no-permanent-change scenarios.'}


def run(output):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    if (output/'results.json').exists():raise ValueError('Completed study exists; choose a new output directory')
    inputs={p:sha(ROOT/p) for p in ('role_detection.py','role_research.py','recommendations.py','backtest.py','analytics.py')}
    write(output/'protocol.json',PROTOCOL);write(output/'detector-policy.json',POLICY)
    seasons={};meta={}
    for s in ('2023-24','2024-25','2025-26'):seasons[s],meta[s]=read_season(s)
    result={'version':PROTOCOL['version'],'protocol':PROTOCOL,'policy':POLICY,'sources':inputs,'datasets':meta,'historical':{},'generatedAt':datetime.now(timezone.utc).isoformat(),'probabilitiesAdjusted':False}
    for s,p in [('2024-25','2023-24'),('2025-26','2024-25')]:
        print('Chronological evaluation',s,flush=True);start=time.monotonic();rows,fs,episodes,q=historical(s,seasons[p],seasons[s])
        result['historical'][s]=summarize(rows,fs,episodes);result['historical'][s]['quality'].update(q)
        for label,items in [('detections',rows),('milestones',fs),('episodes',episodes)]:
            with gzip.open(output/f'{s}-{label}.jsonl.gz','wt') as f:
                for r in items:f.write(json.dumps(r,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n')
        print(s,len(rows),'appearances',len(fs),'milestones',round(time.monotonic()-start,2),'seconds',flush=True)
    print('Known-truth synthetic false alarms and delays',flush=True);result['simulation']=simulations()
    print('Independent-seed simulation validation',flush=True);result['simulationValidation']=simulations(SEED+17)
    print('Stronger serial-correlation stationary stress',flush=True);result['serialStress']=simulations(SEED+31,.6,('stationary',))
    for p,h in inputs.items():
        if sha(ROOT/p)!=h:raise ValueError('Source changed during research: '+p)
    for m in meta.values():
        if sha(ROOT/m['path'])!=m['sha256']:raise ValueError('Archive changed')
    write(output/'results.json',result);print('Completed',output,flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',default=str(ROOT/'reports/role-change-detection'));run(p.parse_args().output)
