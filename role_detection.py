"""Descriptive pregame rotation monitoring. No probability/eligibility outputs.

Fixed, auditable rules; no fitted parameters, dependencies or provider requests.
Repeated-look error is measured in offline research, not equated to one p-value.
"""
from datetime import date
import hashlib
import json
import math
import statistics as st

VERSION='role-rotation-monitor-v2'
POLICY={'version':VERSION,'reference':20,'possibleWindow':5,'sustainedWindow':10,
 'possibleAdjustedP':.10/82,'sustainedAdjustedP':.05/82,'minimumCliff':.45,
 'seasonLookBudget':82,'possibleSeasonAlpha':.10,'sustainedSeasonAlpha':.05,
 'channels':{'MIN':{'absolute':5.,'relative':.20,'scaleFloor':3.},
             'FGA36':{'absolute':3.,'relative':.25,'scaleFloor':2.},
             'FG3A36':{'absolute':1.5,'relative':.35,'scaleFloor':1.}},
 'minimumRateMinutes':5,'minimumCurrentSeasonRecent':5,'persistenceHalves':5,
 'volatilityCV':.25,'longGapDays':45,'cusumDrift':.5,'cusumLimit':5.,
 'inference':'Fixed six-test Holm family, including missing channels, plus nominal 82-look Bonferroni budget. Rank p-values are approximate and dependent appearances are empirically stress-tested; not a guaranteed season-wide error rate.',
 'probabilitiesAdjusted':False,'eligibilityAdjusted':False}
POLICY_SHA=hashlib.sha256(json.dumps(POLICY,sort_keys=True,separators=(',',':')).encode()).hexdigest()
LABELS={'stable':'Stable role','possible':'Possible change','sustained':'Sustained change','insufficient':'Insufficient evidence'}


def number(v):return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)
def auxiliary(rows):
    """Additional cached fields from an already-authorized PlayerGameLog call.

    Do not change the normalized game or frozen shadow auxiliary dictionaries.
    Absent tracked opportunities and starting roles are never synthesized.
    """
    out={}
    for r in rows:
        key=str(r.get('Game_ID') or r.get('GAME_ID') or '')
        vals={k:float(r[k]) for k in ('FGA','FG3A') if number(r.get(k)) and r[k]>=0}
        if key and vals:out[key]=vals
    return out


def clean(current,prior,day):
    date.fromisoformat(day);seen={};groups=[];quality={'duplicateGames':0,'futureExcluded':0,'invalidExcluded':0,'conflicts':0}
    for rows in (current,prior):
        group=[]
        for g in sorted(rows,key=lambda v:(str(v.get('date','')),str(v.get('id',''))),reverse=True):
            try:gd=str(g['date']);date.fromisoformat(gd);key=str(g['id']);minutes=g['MIN']
            except (KeyError,ValueError,TypeError):quality['invalidExcluded']+=1;continue
            if gd>=day:quality['futureExcluded']+=1;continue
            if not key or not number(minutes) or not 0<minutes<=80 or not g.get('team'):
                quality['invalidExcluded']+=1;continue
            sig=(gd,g['team'],minutes,g.get('FGA'),g.get('FG3A'))
            if key in seen:
                quality['duplicateGames']+=1;quality['conflicts']+=int(seen[key]!=sig);continue
            seen[key]=sig;group.append(g)
        groups.append(group)
    return groups[0],groups[1],quality


def rank_test(recent,reference):
    """Two-sided tie-corrected Mann–Whitney normal approximation + Cliff delta.

    Not an exact small-sample p-value and not independent of adjacent looks.
    Domain effects and persistence are required in addition to this statistic.
    """
    n,m=len(recent),len(reference)
    if min(n,m)<5:return None
    u=sum((a>b)+.5*(a==b) for a in recent for b in reference)
    counts={}
    for x in recent+reference:counts[x]=counts.get(x,0)+1
    N=n+m;ties=sum(t**3-t for t in counts.values());variance=n*m/12*((N+1)-ties/(N*(N-1)))
    delta=2*u/(n*m)-1
    z=max(0,abs(u-n*m/2)-.5)/math.sqrt(variance) if variance>0 else 0
    return {'p':math.erfc(z/math.sqrt(2)),'cliff':delta,'method':'tie-corrected normal approximation; per-look only'}


def holm(tests):
    ordered=sorted(tests,key=lambda v:v['p']);last=0.
    for i,r in enumerate(ordered):
        last=max(last,min(1.,(6-i)*r['p']));r['adjustedP']=last
    return tests


def robust_scale(values,floor):
    med=st.median(values)
    return max(floor,1.4826*st.median(abs(v-med) for v in values))


def change_point(values,dates):
    """Penalized two-segment location diagnostic, never a causal change date."""
    n=len(values)
    if n<20:return None
    scale=robust_scale(values,3);med=st.median(values)
    clipped=[min(med+3*scale,max(med-3*scale,v)) for v in values]
    total=sum(clipped);squares=sum(x*x for x in clipped);sse=squares-total*total/n
    prefix=0.;best=None
    for k,x in enumerate(clipped,1):
        prefix+=x
        if k<5 or n-k<5:continue
        gain=prefix*prefix/k+(total-prefix)**2/(n-k)-total*total/n
        value={'gain':gain,'index':k,'firstAfterDate':dates[k],'beforeN':k,'afterN':n-k}
        if best is None or gain>best['gain']:best=value
    if best is None:return None
    penalty=2*math.log(n)*scale*scale
    return {**best,'penalty':penalty,'supported':best['gain']>penalty,'method':'winsorized two-segment SSE; minimum 5 appearances per segment; exploratory location'}


def cusum(recent,reference,floor):
    median=st.median(reference);scale=robust_scale(reference,floor);up=down=maximum=0.
    for x in reversed(recent):
        z=max(-2.5,min(2.5,(x-median)/scale))
        up=max(0.,up+z-POLICY['cusumDrift']);down=max(0.,down-z-POLICY['cusumDrift']);maximum=max(maximum,up,down)
    return {'up':up,'down':down,'maximum':maximum,'limit':POLICY['cusumLimit'],
            'changed':max(up,down)>=POLICY['cusumLimit'],'method':'bounded robust standardized two-sided CUSUM, local window'}


def detect(current,prior,day,team,*,identity_verified=True):
    current,prior,quality=clean(current,prior,day)
    history=sorted(current+prior,key=lambda g:(g['date'],g['id']),reverse=True)
    team_run=[]
    for g in history:
        if g['team']!=team:break
        team_run.append(g)
    current_ids={g['id'] for g in current};current_recent=sum(g['id'] in current_ids for g in team_run[:10])
    different=bool(history and (history[0]['team']!=team or len(team_run)<len(history)))
    # A first observed move is descriptive team evidence, not a permanent role.
    transfer=different and len(team_run)<25
    latest=history[0]['date'] if history else None
    gap=(date.fromisoformat(day)-date.fromisoformat(latest)).days if latest else None
    metrics={};tests=[]
    def values(rows,key):
        result=[]
        for g in rows:
            v=g.get('FGA' if key=='FGA36' else 'FG3A' if key=='FG3A36' else key)
            if not number(v) or v<0:continue
            if key.endswith('36'):
                if g['MIN']<POLICY['minimumRateMinutes']:continue
                v=36*v/g['MIN']
            result.append(float(v))
        return result
    # No older-team observations are silently treated as the current rotation.
    for key,rule in POLICY['channels'].items():
        windows=[]
        for w in (POLICY['possibleWindow'],POLICY['sustainedWindow']):
            a=values(team_run[:w],key);b=values(team_run[w:w+20],key)
            if len(a)!=w or len(b)!=20:continue
            med_a,med_b=st.median(a),st.median(b);delta=med_a-med_b;relative=abs(delta)/max(abs(med_b),rule['scaleFloor'])
            rank=rank_test(a,b);half1=st.median(a[:5])-med_b;half2=st.median(a[5:])-med_b if w==10 else None
            persistence=w==10 and half1*delta>0 and half2*delta>0 and min(abs(half1),abs(half2))>=.6*rule['absolute']
            domain=abs(delta)>=rule['absolute'] and relative>=rule['relative'] and abs(rank['cliff'])>=POLICY['minimumCliff']
            row={'channel':key,'window':w,'recentMedian':med_a,'referenceMedian':med_b,'difference':delta,'relativeDifference':relative,
                 'recentMean':st.mean(a),'referenceMean':st.mean(b),'persistence':persistence,'domainEffect':domain,
                 **rank,'cusum':cusum(a,b,rule['scaleFloor'])}
            tests.append(row);windows.append(row)
        metrics[key]={'recentAvailable':len(values(team_run[:10],key)),'referenceAvailable':len(values(team_run[10:30],key)),
                      'windows':windows,'unit':'attempts per 36 observed minutes' if key.endswith('36') else 'minutes'}
    holm(tests)
    sufficient=bool(identity_verified and len(team_run)>=25 and current_recent>=POLICY['minimumCurrentSeasonRecent'] and gap is not None and gap<=45 and not quality['conflicts'])
    sustained=[r for r in tests if current_recent==10 and r['window']==10 and r['domainEffect'] and r['persistence'] and r['adjustedP']<=POLICY['sustainedAdjustedP']]
    possible=[r for r in tests if r['domainEffect'] and r['adjustedP']<=POLICY['possibleAdjustedP']]
    state='insufficient' if not sufficient else 'sustained' if sustained else 'possible' if possible else 'stable'
    signals=sustained if state=='sustained' else possible if state=='possible' else []
    mins=values(team_run[:10],'MIN');mean=st.mean(mins) if mins else None;sd=st.pstdev(mins) if mins else None
    warnings=[]
    if state in ('possible','sustained'):
        warnings.append(LABELS[state]+' in observed '+', '.join(sorted({r['channel'] for r in signals}))+'. Statistical evidence, not a confirmed coaching or injury report.')
    if not sufficient:warnings.append('Insufficient same-team, current-season or fresh history for a stable/change classification.')
    if transfer:warnings.append('New team context; earlier team history may not describe this rotation.')
    if mean and sd/mean>=POLICY['volatilityCV']:warnings.append('Recent minutes are volatile; this alone does not confirm a role change.')
    ordered=list(reversed(team_run[:40]));cp=change_point([g['MIN'] for g in ordered],[g['date'] for g in ordered])
    prior_mean=st.mean(g['MIN'] for g in prior) if prior else None
    current_mean=st.mean(g['MIN'] for g in current) if current else None
    return {'version':VERSION,'policySha256':POLICY_SHA,'state':state,'label':LABELS[state],'asOfDate':day,
         'historyThrough':latest,'sameTeamAppearances':len(team_run),'currentSeasonRecentAppearances':current_recent,
         'teamChangedRecently':transfer,'historyGapDays':gap,'identityVerified':identity_verified,
         'minutes':{'last5Mean':st.mean(g['MIN'] for g in team_run[:5]) if team_run else None,'last10Mean':mean,
             'last10SD':sd,'last10CV':sd/mean if mean else None,'seasonMean':current_mean,'priorSeasonMean':prior_mean},
         'channels':metrics,'signals':signals,'changePoint':cp,'quality':quality,'warnings':warnings,
         'coverage':{'startingHistory':'Unavailable unless explicitly verified; not inferred from box scores',
             'reboundChances':'Unavailable','potentialAssists':'Unavailable',
             'FGA':metrics['FGA36']['recentAvailable'],'FG3A':metrics['FG3A36']['recentAvailable']},
         'interpretation':'Descriptive conditional-on-appearance monitoring. Stable applies only to observed channels; no permanent-role claim.',
         'probabilitiesAdjusted':False,'eligibilityAdjusted':False}


def monitored_games(data):
    """Merge only additional cache fields with their exact saved game IDs."""
    if not data:return []
    raw=data.get('roleAuxiliary',{});existing=data.get('auxiliary',{});out=[]
    for g in data.get('games',[]):
        extra={**existing.get(g.get('id'),{}),**raw.get(g.get('id'),{})}
        out.append({**g,**{k:v for k,v in extra.items() if k in ('FGA','FG3A') and number(v) and v>=0}})
    return out
