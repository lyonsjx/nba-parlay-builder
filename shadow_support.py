"""Research support checks derived from the original frozen ticket generator.

No fitted values or production selection rules live here. This policy only
restricts paired research evaluation; it never promotes an old forecast.
"""
from datetime import date
import itertools
import math
from joint_data import DEFAULT_SETTINGS,METRICS

POLICY_VERSION='historical-generator-support-v2'
WARNING_CODES={'Fewer than ten earlier appearances':'insufficient_earlier_appearances',
 'Recent minutes below historical support':'recent_minutes_below_20',
 'Latest historical team differs from current team':'latest_team_changed',
 'Marginal outside historical .60–.95 support':'marginal_outside_060_095'}


def families(legs):
    n=len(legs)
    if not n:return []
    games={str(l['gameId']) for l in legs};players={str(l['playerId']) for l in legs};metrics={l['metric'] for l in legs}
    result=[]
    if len(players)==1 and n<=4:result.append('same_player')
    if len(games)==1 and len(players)==n:
        teams={l.get('team') for l in legs}
        if len(teams)==1:result.append('teammates')
        elif len(teams)==2:result.append('opponents')
    if len(games)==n:result.append('cross_game')
    if len(games)>=2 and len(metrics)==min(n,4) and (n==2 or len(players)<n):result.append('mixed_slate')
    return result


def support(legs,records):
    reasons=[];unknown=[]
    def issue(code,category='model_limitation',key=None,detail=None):
        value={'code':code,'category':category}
        if key:value['legKey']=key
        if detail is not None:value['detail']=detail
        if value not in reasons:reasons.append(value)
    if not 2<=len(legs)<=8:issue('ticket_size_outside_2_8')
    if any(l.get('metric') not in METRICS for l in legs):issue('unsupported_stat_category')
    try:matching=families(legs)
    except KeyError:matching=[]
    if not matching:issue('structure_outside_historical_sampling_families','validation_policy')
    for l in legs:
        if l.get('metric') in METRICS and l.get('threshold') not in DEFAULT_SETTINGS['targets'][l['metric']]:issue('threshold_outside_historical_grid')
    identities=[(str(l.get('gameId')),str(l.get('playerId')),l.get('metric')) for l in legs]
    if len(set(identities))!=len(identities):issue('duplicate_player_stat','validation_policy')
    for l in legs:
        key=l.get('key');r=records.get(key,{})
        for warning in r.get('domainWarnings',[]):issue(WARNING_CODES.get(warning,warning),'model_limitation',key)
        earlier=r.get('earlier',[]);model_leg=r.get('leg',{})
        probability=model_leg.get('probability',l.get('recommendation',{}).get('estimatedHit'))
        if 'probability' not in model_leg and probability is not None:probability/=100
        if isinstance(probability,(int,float)) and math.isfinite(probability) and not .6<=probability<=.95:issue('marginal_outside_060_095',key=key)
        if earlier:
            minutes=sum(g['MIN'] for g in earlier)/len(earlier)
            if minutes<DEFAULT_SETTINGS['minimumRecentMinutes']:issue('recent_minutes_below_20',key=key)
            if earlier[0]['team']!=l.get('team'):issue('latest_team_changed',key=key)
        rec=l.get('recommendation',{});current_n=r.get('currentN',rec.get('current',{}).get('n'))
        prior_n=r.get('priorN',rec.get('prior',{}).get('n'))
        if current_n is not None and prior_n is not None and current_n+prior_n<10:issue('insufficient_earlier_appearances',key=key)
        asof=r.get('asOfDate',rec.get('asOfDate'))
        if asof and earlier:
            age=(date.fromisoformat(asof)-date.fromisoformat(earlier[0]['date'])).days
            if age>240:issue('history_older_than_240_days',key=key)
            first=r.get('seasonFirstDate')
            if first:
                elapsed=(date.fromisoformat(asof)-date.fromisoformat(first)).days
                if min(age,elapsed)>30:issue('inactive_over_30_in_season_days',key=key)
            elif current_n and age>30:issue('inactive_over_30_in_season_days',key=key)
            elif current_n==0 and age>30:
                unknown.append({'code':'season_opening_date_missing_for_inactivity_check','category':'validation_policy','legKey':key})
    return {'policyVersion':POLICY_VERSION,'status':'out_of_support' if reasons else 'unverified' if unknown else 'supported',
            'reasons':reasons,'unverifiedChecks':unknown,'samplingFamilies':matching}
