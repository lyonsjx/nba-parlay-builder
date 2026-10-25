"""Research wrapper around the unchanged, hash-pinned historical model."""
from pathlib import Path
import hashlib
import json
import math
from statistics import mean
from betlog import instant
from recommendations import assess_leg, _completed_games
from joint_models import features, logistic_predict, FEATURE_NAMES
from shadow_support import support

ROOT=Path(__file__).resolve().parent
ARTIFACT=ROOT/'reports/joint-probability-2025-26/historical-dependency-v1.json'
EXPECTED_HASH='5204f8a98715f90b4d6d5bf3b00f6566a4884b7ed6e9cbd32e7936cc2356cf18'
CORE=('PTS','REB','AST','FG3M')


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def source_hashes():
    files=('recommendations.py','analytics.py','points.py','points_feed.py','moviodds_feed.py','betlog.py','server.py',
           'forecast_log.py','web/points.js','web/points-math.mjs','web/candidate-pool.mjs','web/leg-rankings.mjs','web/ticket-selections.mjs','web/ticket-goal.mjs','web/scan-markets.mjs',
           'web/joint-probability.mjs','web/parlay-optimizer.mjs','web/parlay-lab.js','web/parlay-worker.mjs',
           'shadow_models.py','shadow_forecasts.py','shadow_settlement.py','shadow_evaluation.py','shadow_service.py','shadow_history.py','shadow_support.py','shadow_diagnostics.py','web/shadow-client.js','joint_models.py','joint_data.py')
    return {f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in files if (ROOT/f).exists()}


def auxiliary(rows):
    """Preserve shooting opportunities from an existing PlayerGameLog response.

    Normalized production game rows are not touched. Missing is never zero.
    """
    result={}
    for r in rows:
        vals=[r.get(k) for k in ('FGA','FTA','TOV')]
        if all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and v>=0 for v in vals):
            result[str(r.get('Game_ID') or r.get('GAME_ID'))]={'FGA':vals[0],'FTA':vals[1],'TOV':vals[2]}
    return result


def history_feature(row,current,prior,now):
    """Recheck the same posterior and retain exactly the earlier feature inputs."""
    rec=row.get('recommendation') or {}
    if current is None or prior is None:return {'valid':False,'reason':'history_missing'}
    for data in (current,prior):
        try:
            if instant(data['fetchedAt'])>now:return {'valid':False,'reason':'history_fetched_after_context'}
        except (KeyError,ValueError):return {'valid':False,'reason':'history_provenance_missing'}
    context={k:rec[k] for k in ('version','currentSeason','priorSeason','seasonType','asOfDate','basePriorGames') if k in rec}
    try:
        checked=assess_leg(row,context,current,prior,now=now)
        if not checked['eligible'] or checked['status']!='ready':return {'valid':False,'reason':'history_or_model_ineligible'}
        if any(abs(checked[k]-rec[k])>1e-9 for k in ('estimatedHit','lower','upper')):
            return {'valid':False,'reason':'posterior_snapshot_mismatch'}
        cur=_completed_games(current['games'],rec['asOfDate'])
        old=_completed_games(prior['games'],rec['asOfDate'],[g['id'] for g in cur])
        recent=(cur+old)[:10]
        provenance=[{'season':d.get('season'),'fetchedAt':d['fetchedAt'],'sha256':digest(d),'auxiliarySource':d.get('auxiliarySource')} for d in (current,prior)]
        earlier=[]
        for g in recent:
            aux=(current.get('auxiliary',{}).get(g['id']) if g in cur else prior.get('auxiliary',{}).get(g['id']))
            earlier.append({**{k:g[k] for k in ('id','date','team','MIN',*CORE)},'opportunityInputs':aux})
        result={'valid':True,'provenance':provenance,'earlier':earlier,'domainWarnings':[],
                'currentN':len(cur),'priorN':len(old),'asOfDate':rec['asOfDate'],'seasonFirstDate':current.get('seasonFirstDate')}
        if not recent:raise ValueError('No earlier appearances')
        if len(cur+old)<10:result['domainWarnings'].append('Fewer than ten earlier appearances')
        minutes=mean(g['MIN'] for g in recent)
        if minutes<20:result['domainWarnings'].append('Recent minutes below historical support')
        if recent[0]['team']!=row['team']:result['domainWarnings'].append('Latest historical team differs from current team')
        if not .6<=rec['estimatedHit']/100<=.95:result['domainWarnings'].append('Marginal outside historical .60–.95 support')
        if any(g['opportunityInputs'] is None for g in earlier):
            result.update(available=False,reason='missing_opportunity_inputs');return result
        proxy=mean((g['opportunityInputs']['FGA']+.44*g['opportunityInputs']['FTA']+g['opportunityInputs']['TOV'])/g['MIN'] for g in earlier)
        stat_mean=mean(g[row['metric']] for g in recent)
        result.update(available=True,leg={'gameId':row['gameId'],'playerId':row['playerId'],'team':row['team'],
            'metric':row['metric'],'threshold':row['threshold'],'probability':rec['estimatedHit']/100,
            'relativeDifficulty':row['threshold']/max(.5,stat_mean),'recentMinutes':minutes,'opportunitiesPerMinute':proxy})
        return result
    except (ValueError,KeyError,TypeError,ZeroDivisionError) as e:
        return {'valid':False,'reason':'feature_history_invalid','detail':str(e)}


class FrozenDependency:
    def __init__(self,path=ARTIFACT):
        self.hash=hashlib.sha256(Path(path).read_bytes()).hexdigest()
        if self.hash!=EXPECTED_HASH:raise ValueError('Frozen dependency artifact hash mismatch')
        manifest=json.loads((ARTIFACT.parent/'frozen-models.json').read_text())
        for name in ('joint_models.py','joint_data.py','recommendations.py'):
            if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=manifest['sourceHashes'][name]:
                raise ValueError('Frozen computation integrity mismatch: '+name)
        self.model=json.loads(Path(path).read_text())
        if self.model['featureNames']!=list(FEATURE_NAMES):raise ValueError('Frozen feature schema mismatch')

    def predict(self,legs,feature_records):
        result={'modelId':'historical-dependency-v1','artifactSha256':self.hash,'probability':None,
                'status':'unavailable','inDomain':False,'warnings':[],
                'assumptions':['Frozen research model, conditional on every player appearing.','No current-game or future history; no refitting.']}
        if not 2<=len(legs)<=8:return {**result,'reason':'model_supports_two_to_eight_legs'}
        records=[feature_records.get(l.get('key'),{}) for l in legs]
        checked_support=support(legs,feature_records)
        result['support']=checked_support
        result['warnings']=sorted({w for r in records for w in r.get('domainWarnings',[])})
        if any(not r.get('available') for r in records):
            return {**result,'reason':'required_live_features_unavailable','details':sorted({r.get('reason','feature_missing') for r in records if not r.get('available')})}
        model_legs=[r['leg'] for r in records]
        # No unsupported contract defaults, mixed percent/fraction units or
        # stale feature marginals may silently enter the frozen transform.
        for row,model_leg in zip(legs,model_legs):
            if any(str(row.get(k))!=str(model_leg.get(k)) for k in ('gameId','playerId','metric','threshold')):
                return {**result,'reason':'feature_contract_mismatch'}
            if not isinstance(model_leg.get('team'),str) or not model_leg['team'].strip() or model_leg['team']!=row.get('team'):
                return {**result,'reason':'feature_team_missing_or_mismatched'}
            p=model_leg.get('probability');rec_p=row.get('recommendation',{}).get('estimatedHit')
            if not isinstance(p,(float,int)) or not math.isfinite(p) or not 0<=p<=1 or rec_p is None or abs(p-rec_p/100)>1e-12:
                return {**result,'reason':'feature_probability_scale_or_marginal_mismatch'}
            if any(not isinstance(model_leg.get(k),(int,float)) or not math.isfinite(model_leg[k]) or model_leg[k]<0 for k in ('relativeDifficulty','recentMinutes','opportunitiesPerMinute')):
                return {**result,'reason':'feature_numeric_input_invalid'}
        warnings=sorted({w for r in records for w in r.get('domainWarnings',[])})
        try:
            p=logistic_predict(self.model,model_legs)
            return {**result,'probability':p,'status':'available','inDomain':checked_support['status']=='supported','warnings':warnings,
                    'featureNames':list(FEATURE_NAMES),'featureVector':features(model_legs).tolist(),'modelLegs':model_legs}
        except (ValueError,TypeError,KeyError,OverflowError) as e:
            return {**result,'reason':'model_evaluation_failed','detail':str(e)}
