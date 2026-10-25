"""Isolated future pricing-shadow harness; never wired to live recommendations.

A caller must supply a version/hash-specific human approval record. No activation
endpoint exists. This module is not deployed with the lightweight collector.
"""
import json,hashlib,math,uuid
from pathlib import Path
from pricing_dataset import clean_legs,normalize,epoch,stamp,digest,FEATURE_SCHEMA,encode
from pricing_models import predict

def record_prediction(store,artifact,approval,legs,predicted_at=None):
    at=predicted_at or store.clock()
    if epoch(at) is None or abs(epoch(at)-epoch(store.clock()))>120:raise ValueError('Pricing shadow predictions must be recorded prospectively at current server time')
    path=Path(artifact);sha=hashlib.sha256(path.read_bytes()).hexdigest();model=json.loads(path.read_text())
    if approval.get('decision')!='approved-pricing-shadow' or approval.get('version')!=model.get('version') or approval.get('artifactSha256')!=sha or not approval.get('approvedBy') or epoch(approval.get('approvedAt')) is None or epoch(approval['approvedAt'])>epoch(at):raise ValueError('Explicit version/hash-specific pricing shadow approval required')
    for period in ('trainedThrough','validationThrough'):
        if model.get(period) and model[period]>=at[:10]:raise ValueError('Model training/validation must precede this pricing prediction')
    # A placeholder quote is used only to validate contracts/quote-time inputs.
    row=normalize({'book':legs[0].get('book') if legs else None,'legs':legs,'american':100,'observedAt':at,'recordedAt':at,'allLegsAccepted':True,'status':'accepted','quoteBasis':'pre-boost'},at)
    if not row['trainingEligible']:raise ValueError('Unsupported, stale or unverified prediction inputs')
    y=predict(model,row);decimal=row['individualProduct']*math.exp(y)
    if not math.isfinite(decimal) or decimal<=1:raise ValueError('Unsupported estimated price')
    ident=str(uuid.uuid4());width=model.get('intervalHalfWidthLog');payload={'id':ident,'modelId':'sgp-pricing-adjustment','version':model['version'],'artifactSha256':sha,'approval':approval,'book':row['book'],'gameId':row['gameId'],'ticketId':row['ticketId'],'predictedAt':at,'individualProduct':row['individualProduct'],'legs':row['legs'],'features':row['features'],'featureHash':row['featureHash'],'featureSchema':FEATURE_SCHEMA,'estimatedLogAdjustment':y,'estimatedDecimal':decimal,'interval': [max(1.,row['individualProduct']*math.exp(y-width)),row['individualProduct']*math.exp(y+width)] if width is not None else None,'status':'awaiting-actual-quote','researchOnly':True,'executable':False}
    with store.db() as db:db.execute('INSERT INTO pricing_shadow VALUES(?,?,?,?,?,?,?)',(ident,payload['modelId'],payload['version'],payload['book'],payload['ticketId'],at,encode(payload)))
    store.cached=None;return payload

def evaluate(store,prediction_id,observation_id):
    with store.db() as db:
        p=db.execute('SELECT payload FROM pricing_shadow WHERE id=?',(prediction_id,)).fetchone();q=db.execute('SELECT o.payload,s.comparable,s.conflict FROM pricing_observations o JOIN pricing_samples s ON s.id=o.id WHERE o.id=?',(observation_id,)).fetchone()
        if not p:raise ValueError('Prediction unavailable')
        if not q:return {'status':'awaiting-actual-quote'}
        p=json.loads(p[0]);r=json.loads(q[0]);age=epoch(r['observedAt'])-epoch(p['predictedAt']) if epoch(r['observedAt']) else -1
        prices=lambda ls:sorted((str(l['playerId']),l['metric'],l['threshold'],l.get('resolvedDecimal'),l.get('checkedAt')) for l in ls)
        if not q[1] or q[2] or p['book']!=r['book'] or p['ticketId']!=r['ticketId'] or not 0<=age<=900 or prices(p['legs'])!=prices(r['legs']):raise ValueError('Actual quote is not the same supported ticket/price snapshot after this prediction')
        ident=digest([prediction_id,observation_id]);actual=r['actualPreBoostDecimal'];value={'id':ident,'predictionId':prediction_id,'observationId':observation_id,'evaluatedAt':store.clock(),'actualPreBoostDecimal':actual,'estimatedDecimal':p['estimatedDecimal'],'absoluteLogError':abs(math.log(p['estimatedDecimal'])-math.log(actual)),'percentageError':(p['estimatedDecimal']/actual-1)*100,'intervalCovered':p['interval'][0]<=actual<=p['interval'][1] if p['interval'] else None,'correctionOf':r.get('supersedesSourceKey'),'status':'matched-actual-quote','researchOnly':True}
        db.execute('INSERT OR IGNORE INTO pricing_evaluations VALUES(?,?,?,?,?)',(ident,prediction_id,observation_id,value['evaluatedAt'],encode(value)))
        saved=db.execute('SELECT payload FROM pricing_evaluations WHERE id=?',(ident,)).fetchone()[0]
    store.cached=None;return json.loads(saved)
