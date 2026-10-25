"""Separate prediction availability, support, research policy and settlement.

Original snapshots are never rewritten by diagnostics. Reasons can overlap;
operational status is exclusive. Monetary/journal data are excluded from CSV.
"""
from collections import Counter
import csv
import io
import itertools
import math
from shadow_support import support

MODEL_HASH='5204f8a98715f90b4d6d5bf3b00f6566a4884b7ed6e9cbd32e7936cc2356cf18'
FEATURE_ERRORS={'feature_history_invalid','posterior_snapshot_mismatch','feature_contract_mismatch','feature_team_missing_or_mismatched',
 'feature_probability_scale_or_marginal_mismatch','feature_numeric_input_invalid'}
LOADING_ERRORS={'artifact_integrity_failure','model_loading_failed'}


def characteristics(legs):
    pairs=list(itertools.combinations(legs,2))
    same_player=sum(a['gameId']==b['gameId'] and str(a['playerId'])==str(b['playerId']) for a,b in pairs)
    same_team=sum(a['gameId']==b['gameId'] and str(a['playerId'])!=str(b['playerId']) and a.get('team')==b.get('team') for a,b in pairs)
    opposite=sum(a['gameId']==b['gameId'] and a.get('team')!=b.get('team') for a,b in pairs)
    return {'size':len(legs),'categories':sorted({l['metric'] for l in legs}),'uniquePlayers':len({str(l['playerId']) for l in legs}),
        'uniqueGames':len({l['gameId'] for l in legs}),'samePlayerPairs':same_player,'sameTeamPairs':same_team,'opponentPairs':opposite,
        'samePlayer':bool(same_player),'sameTeam':bool(same_team),'opposingPlayers':bool(opposite),
        'crossGame':len({l['gameId'] for l in legs})>1,'mixedCategory':len({l['metric'] for l in legs})>1}


def diagnose(row):
    model=row['dependency'];refs=row.get('featureReferences',{});checked=support(row['legs'],refs)
    probability=model.get('probability')
    available=model.get('status')=='available' and isinstance(probability,(int,float)) and math.isfinite(probability) and 0<=probability<=1
    identity_ok=model.get('modelId')=='historical-dependency-v1' and model.get('artifactSha256')==MODEL_HASH
    available=available and identity_ok
    details=sorted({model.get('reason')} - {None} | set(model.get('details',[])))
    details+=sorted({r['reason'] for r in refs.values() if r.get('reason')})
    details=sorted(set(details))
    if model.get('status')=='available' and not identity_ok:details.append('model_artifact_identity_mismatch')
    loading=bool(set(details)&(LOADING_ERRORS|{'model_artifact_identity_mismatch'}))
    feature_failure=bool(set(details)&FEATURE_ERRORS)
    evaluation_failure='model_evaluation_failed' in details
    recorded_support='not_evaluated' if model.get('status')!='available' else 'supported' if model.get('inDomain') else 'unverified' if model.get('support',{}).get('status')=='unverified' else 'excluded'
    # Never retroactively promote an archived exclusion, even if a new checker
    # can reconstruct more data or a different implementation would admit it.
    checked_supported=available and model.get('inDomain') is True and checked['status']=='supported'
    status=('validation_policy' if not row['eligible'] else 'model_loading_failure' if loading else
            'feature_generation_failure' if feature_failure else 'model_evaluation_failure' if evaluation_failure else
            'out_of_support' if model.get('reason')=='historical_support_exclusion' else
            'support_unverified' if model.get('reason')=='historical_support_unverified' else
            'missing_data' if not available and model.get('reason')!='model_supports_two_to_eight_legs' else
            'out_of_support' if checked['status']=='out_of_support' or available and recorded_support=='excluded' else
            'support_unverified' if checked['status']=='unverified' else 'supported')
    missing=[]
    for l in row['legs']:
        f=refs.get(l.get('key'),{})
        for g in f.get('earlier',[]):
            if g.get('opportunityInputs') is None:missing.append({'playerId':str(l['playerId']),'gameId':g['id'],'fields':['FGA','FTA','TOV']})
    return {'forecastId':row['id'],'identity':row['identity'],'primary':row['primary'],'book':row['book'],'predictedAt':row['predictedAt'],
        'eligiblePregame':bool(row['eligible']),'state':row['state'],'characteristics':characteristics(row['legs']),
        'numericalPredictionAvailable':available,'recordedSupport':recorded_support,'checkedSupport':checked,
        'pairedReadyBeforeSettlement':checked_supported and row['eligible'],'status':status,'missingFeatures':missing,
        'availabilityReasons':details,'researchEligibilityReasons':row['eligibilityReasons'],
        'featureGenerationFailure':feature_failure,'modelLoadingFailure':loading,'modelEvaluationFailure':evaluation_failure}


def paired_ready(row):return diagnose(row)['pairedReadyBeforeSettlement']


def rate(n,d):return {'numerator':n,'denominator':d,'percent':100*n/d if d else None}

def coverage(rows):
    ds=[diagnose(r) for r in rows];eligible=[d for d in ds if d['eligiblePregame']];primary=[d for d in eligible if d['primary']]
    def stats(items):
        reasons=Counter(reason['code'] for d in items for reason in {r['code']:r for r in d['checkedSupport']['reasons']}.values())
        # Every ticket contributes at most one count per reason, regardless of
        # repeated stats from the same player or repeated missing game fields.
        unknown=Counter(code for d in items for code in {r['code'] for r in d['checkedSupport']['unverifiedChecks']})
        return {'total':len(items),'available':sum(d['numericalPredictionAvailable'] for d in items),
            'unavailable':sum(not d['numericalPredictionAvailable'] for d in items),
            'recordedSupported':sum(d['numericalPredictionAvailable'] and d['recordedSupport']=='supported' for d in items),
            'recordedOutOfSupport':sum(d['recordedSupport']=='excluded' for d in items),
            'checkedOutOfSupport':sum(d['checkedSupport']['status']=='out_of_support' for d in items),
            'supportUnverified':sum(d['checkedSupport']['status']=='unverified' for d in items),
            'supported':sum(d['pairedReadyBeforeSettlement'] for d in items),
            'availabilityCoverage':rate(sum(d['numericalPredictionAvailable'] for d in items),len(items)),
            'pairedReadyCoverage':rate(sum(d['pairedReadyBeforeSettlement'] for d in items),len(items)),
            'statuses':dict(Counter(d['status'] for d in items)),
            'featureGenerationFailures':sum(d['featureGenerationFailure'] for d in items),
            'modelLoadingFailures':sum(d['modelLoadingFailure'] for d in items),'modelEvaluationFailures':sum(d['modelEvaluationFailure'] for d in items),
            'supportReasons':dict(reasons),'unverifiedChecks':dict(unknown),
            'pendingSettlement':sum(d['state'] in ('pending','awaiting_data','review_required') for d in items),
            'missingAndSupportReasons':sum(not d['numericalPredictionAvailable'] and bool(d['checkedSupport']['reasons']) for d in items)}
    by_book={b:{'snapshots':stats([d for d in eligible if d['book']==b]),'primary':stats([d for d in primary if d['book']==b])} for b in ('fanduel','bet365')}
    by_type={key:{'snapshots':stats([d for d in eligible if d['characteristics'][key]]),'primary':stats([d for d in primary if d['characteristics'][key]])}
             for key in ('samePlayer','sameTeam','opposingPlayers','crossGame','mixedCategory')}
    def ids(predicate):return {d['identity'] for d in eligible if predicate(d)}
    unavailable_ids=ids(lambda d:not d['numericalPredictionAvailable']);ood_ids=ids(lambda d:d['recordedSupport']=='excluded')
    return {'policyVersion':'historical-generator-support-v2','snapshots':stats(eligible),'primary':stats(primary),
        'sixLegPrimary':stats([d for d in primary if d['characteristics']['size']==6]),'sevenLegPrimary':stats([d for d in primary if d['characteristics']['size']==7]),
        'sportsbooks':by_book,'dependencyTypes':by_type,
        'canonicalTickets':{'total':len(ids(lambda d:True)),'everUnavailable':len(unavailable_ids),'everRecordedOutOfSupport':len(ood_ids),
                            'unavailableAndOutOfSupportAcrossSnapshots':len(unavailable_ids&ood_ids),
                            'everAvailable':len(ids(lambda d:d['numericalPredictionAvailable']))},
        'notes':['Available means a numerical frozen-model prediction exists, even when it is outside historical support.',
                 'Primary coverage uses the earliest eligible snapshot. Later feature recovery never rewrites that prediction.',
                 'Operational statuses are exclusive. Underlying reason counts and dependency-type cohorts overlap.',
                 'A missing prediction is not a failed prediction. Pending settlement is separate from model coverage.',
                 'Checked support now also enforces original historical sampling families and known activity bounds. Unverifiable activity support is excluded, not assumed.',
                 'Coverage says nothing about predictive accuracy until matching eligible outcomes settle.']}


def diagnostic_csv(rows):
    out=io.StringIO();fields=['forecastId','identity','primary','originallyExcluded','predictedAt','book','ticketSize','categories','uniquePlayers','uniqueGames',
        'samePlayerPairs','sameTeamPairs','opponentPairs','samePlayerCombinations','sameTeamCombinations','opposingPlayerCombinations','modelId','modelArtifactSha256','supportPolicyVersion','eligiblePregame','numericalPredictionAvailable','recordedSupport','checkedSupport','status',
        'missingFeatures','availabilityReasons','supportReasons','unverifiedChecks','researchEligibilityReasons','settlementState']
    writer=csv.DictWriter(out,fieldnames=fields);writer.writeheader()
    for row in rows:
        d=diagnose(row);c=d['characteristics']
        pair_ids={'samePlayerCombinations':[],'sameTeamCombinations':[],'opposingPlayerCombinations':[]}
        for a,b in itertools.combinations(row['legs'],2):
            if a['gameId']!=b['gameId']:continue
            group='samePlayerCombinations' if str(a['playerId'])==str(b['playerId']) else 'sameTeamCombinations' if a.get('team')==b.get('team') else 'opposingPlayerCombinations'
            pair_ids[group].append(f'{a["gameId"]}:{a["playerId"]}/{a["metric"]}/{a["threshold"]}+{b["playerId"]}/{b["metric"]}/{b["threshold"]}')
        writer.writerow({'forecastId':d['forecastId'],'identity':d['identity'],'primary':d['primary'],'originallyExcluded':not d['eligiblePregame'] or d['recordedSupport']!='supported','predictedAt':d['predictedAt'],'book':d['book'],
            'ticketSize':c['size'],'categories':'|'.join(c['categories']),'uniquePlayers':c['uniquePlayers'],'uniqueGames':c['uniqueGames'],
            **{k:c[k] for k in ('samePlayerPairs','sameTeamPairs','opponentPairs')},**{k:'|'.join(v) for k,v in pair_ids.items()},
            'modelId':row['dependency'].get('modelId'),'modelArtifactSha256':row['dependency'].get('artifactSha256'),'supportPolicyVersion':d['checkedSupport']['policyVersion'],'eligiblePregame':d['eligiblePregame'],
            'numericalPredictionAvailable':d['numericalPredictionAvailable'],'recordedSupport':d['recordedSupport'],'checkedSupport':d['checkedSupport']['status'],
            'status':d['status'],'missingFeatures':'|'.join(sorted({f'{m["playerId"]}/{m["gameId"]}:FGA,FTA,TOV' for m in d['missingFeatures']})),
            'availabilityReasons':'|'.join(d['availabilityReasons']),'supportReasons':'|'.join(sorted({r['code'] for r in d['checkedSupport']['reasons']})),
            'unverifiedChecks':'|'.join(sorted({r['code'] for r in d['checkedSupport']['unverifiedChecks']})),
            'researchEligibilityReasons':'|'.join(d['researchEligibilityReasons']),'settlementState':d['state']})
    return out.getvalue()
