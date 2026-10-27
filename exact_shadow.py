"""Isolated prospective comparison for real interactive exact-optimizer outputs."""
from pathlib import Path
from collections import Counter,defaultdict
from datetime import datetime,timezone
import copy,json,math,hashlib
from shadow_forecasts import ShadowStore,Controls,encode,identity,stamp
from shadow_settlement import ShadowSettler
from betlog import instant
from points import quote_is_fresh
from recommendations import assess_leg,_completed_games
from minutes_challenger import MinutesChallenger,MODEL_ID
from sgp_validation import validate_ticket

def digest(v):return hashlib.sha256(encode(v).encode()).hexdigest()
def scores(p,y):
    n=len(y)
    if not n:return {'n':0,'brier':None,'logLoss':None,'predicted':None,'observed':None}
    return {'n':n,'brier':sum((a-b)**2 for a,b in zip(p,y))/n,'logLoss':-sum(math.log(max(1e-12,a if b else 1-a)) for a,b in zip(p,y))/n,'predicted':sum(p)/n,'observed':sum(y)/n}
class ExactShadow:
    def __init__(self,path,history_reader,result_loader,model=None,clock=stamp):
        self.store=ShadowStore(path,Controls());self.history=history_reader;self.clock=clock;self.model_error=None
        try:self.model=model or MinutesChallenger()
        except Exception as e:self.model=None;self.model_error=str(e)
        self.settler=ShadowSettler(self.store,result_loader)
    def capture(self,job):
        result=job['result'];tickets=[t for t in [result.get('primary'),*result.get('alternatives',[])] if t][:8]
        if not tickets:return {'status':'no-tickets','stored':0,'supported':0}
        # Reject mixed-game outputs before opening any archive transaction.
        for ticket in tickets:
            validate_ticket(ticket,job['settings'],ticket['legs'][0]['gameId'])
        logs={};receipts=[];now=self.clock()
        for index,ticket in enumerate(tickets):
            legs=copy.deepcopy(ticket['legs']);baseline=[];challenger=[];valid=True
            for leg in legs:
                rec=leg['recommendation'];p=rec['estimatedHit']/100;baseline.append(p)
                valid=valid and 0<p<1 and rec.get('eligible') is True and instant(leg['startsAt'])>now and quote_is_fresh(leg.get('checkedAt') or leg.get('updatedAt'),now) and not leg.get('priceStale') and not leg.get('offerUnavailable')
                data=[]
                for season in [rec['currentSeason'],rec['priorSeason']]:
                    key=(leg['playerId'],season,rec['seasonType'])
                    if key not in logs:logs[key]=self.history(*key)
                    data.append(logs[key])
                forecast={'modelId':MODEL_ID,'status':'unavailable','probability':None,'reason':self.model_error or 'history_unavailable'}
                provenance=[{'season':d.get('season'),'fetchedAt':d.get('fetchedAt'),'sha256':digest(d)} for d in data if d]
                try:
                    if self.model and all(data):
                        if any(instant(d['fetchedAt'])>now for d in data):raise ValueError('history_after_capture')
                        ctx={k:rec[k] for k in ['version','currentSeason','priorSeason','seasonType','asOfDate','basePriorGames']}
                        checked=assess_leg(leg,ctx,*data,now=now)
                        if not checked.get('eligible') or checked.get('estimatedHit') is None or any(abs(checked[k]-rec[k])>1e-9 for k in ('estimatedHit','lower','upper')) or any(checked.get(k)!=rec.get(k) for k in ('current','prior','priorGames','effectiveGames','roleChanged','priorMinutes','currentMinutes')):raise ValueError('captured_history_changed')
                        cur=_completed_games(data[0]['games'],rec['asOfDate']);prior=_completed_games(data[1]['games'],rec['asOfDate'],[g['id'] for g in cur]);recent=(cur+prior)[:10]
                        if len(recent)<10 or sum(g['MIN'] for g in recent)/10<20:raise ValueError('outside_historical_minutes_support')
                        forecast=self.model.predict(leg,*data,rec['asOfDate'])
                except Exception as e:forecast={'modelId':MODEL_ID,'status':'unavailable','probability':None,'reason':str(e)}
                challenger.append({'legId':leg['id'],**forecast,'provenance':provenance})
            finished=self.clock();valid=valid and all(instant(l['startsAt'])>finished for l in legs)
            cohort={'compatibilityPolicy':result.get('compatibilityPolicy','legacy-unspecified'),'ticketPolicy':'production-sgp-only-v1','matchupMode':job['settings'].get('gameMode','same-game'),'optimizerVersion':result['optimizerVersion'],'selectionPolicyVersion':result['selectionPolicyVersion'],'modelId':MODEL_ID,'artifactSha256':getattr(self.model,'hash',None),'strategy':job['settings']['strategy'],'funding':job['settings']['funding']}
            root=Path(__file__).resolve().parent
            cohort['sourceHashes']={p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in ('exact_shadow.py','parlay_service.py','sgp_feedback.py','sgp_validation.py','web/sgp-contracts.mjs','web/sgp-compatibility.mjs','web/sgp-pricing.mjs','recommendations.py','web/exact-optimizer.mjs','web/exact-candidates.mjs','web/interactive-evidence.mjs')}
            if job.get('captureSource')=='selected-game-lab-v1':
                cohort['captureSource']=job['captureSource']
                cohort['sourceHashes'].update({p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in ('selected_game_lab.py','selected_game_worker.py','web/lab-frontier.mjs','web/automatic-optimizer.mjs')})
            canonical=identity(legs);cohort_id=digest(cohort);key=digest([job['id'],ticket['id'],cohort_id]);ident=encode([canonical,cohort_id])
            supported=all(v['status']=='available' for v in challenger)
            payload={'schemaVersion':'exact-shadow-v1','id':key,'identity':ident,'canonicalTicket':canonical,'ticketId':ticket['id'],'jobId':job['id'],'book':job['settings']['book'],'slate':job['slate'],'predictedAt':finished.isoformat(),'eligible':bool(valid),'cohort':cohort,'cohortId':cohort_id,'selection':'primary' if index==0 else 'alternative','settings':job['settings'],'legs':legs,'baseline':{'modelId':legs[0]['recommendation']['version'],'probabilities':baseline,'probability':math.prod(baseline)},'challenger':{'modelId':MODEL_ID,'status':'available' if supported else 'unavailable','probability':math.prod(v['probability'] for v in challenger) if supported else None,'legs':challenger},'assumptions':['Conditional on confirmed appearance.','Both ticket estimates multiply marginals and assume independence; neither models SGP dependence.','No quote, profitability, promotion, or wager is implied.'],'capturedAt':now.isoformat()}
            with self.store.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                old=db.execute('SELECT id FROM forecasts WHERE id=?',(key,)).fetchone()
                if not old:
                    count=db.execute('SELECT count(*) FROM forecasts WHERE slate=?',(job['slate'],)).fetchone()[0]
                    if count>=1000:receipts.append({'ticketId':ticket['id'],'status':'daily-cap'});continue
                    db.execute('INSERT INTO forecasts(id,identity,book,slate,predicted_at,eligible,payload) VALUES(?,?,?,?,?,?,?)',(key,ident,payload['book'],payload['slate'],payload['predictedAt'],int(valid),encode(payload)))
            # Receipt is written only after forecasts have committed. Retries never invent it.
            if not old:
                committed=self.clock();tip=min(instant(l['startsAt']) for l in legs);pretip=valid and finished<=committed<tip
                receipt={'eligible':bool(pretip),'committedAt':committed.isoformat(),'earliestTipoff':tip.isoformat(),'reason':None if pretip else 'not_durably_captured_before_tipoff'}
                with self.store.connect() as db:
                    db.execute('BEGIN IMMEDIATE');db.execute('INSERT INTO pilot_commits VALUES(?,?,?,?,?)',(key,committed.isoformat(),tip.isoformat(),int(pretip),encode(receipt)))
                    existing=db.execute('SELECT id FROM forecasts WHERE identity=? AND book=? AND slate=? AND is_primary=1',(ident,payload['book'],payload['slate'])).fetchone()
                    if pretip and not existing:db.execute('UPDATE forecasts SET is_primary=1 WHERE id=?',(key,))
            with self.store.connect() as db:receipt=db.execute('SELECT eligible FROM pilot_commits WHERE forecast_id=?',(key,)).fetchone()
            receipts.append({'ticketId':ticket['id'],'forecastId':key,'status':'saved' if receipt and receipt[0] else 'excluded','challengerSupported':supported,'legs':[{'name':l['name'],'metric':l['metric'],'threshold':l['threshold'],'baseline':p,'challenger':f.get('probability'),'projectedMinutes':f.get('context',{}).get('projectedMinutes'),'reason':f.get('reason')} for l,p,f in zip(legs,baseline,challenger)]})
        return {'status':'saved' if all(r['status']=='saved' for r in receipts) else 'partial','stored':sum(r['status']=='saved' for r in receipts),'supported':sum(r.get('challengerSupported',False) and r['status']=='saved' for r in receipts),'modelId':MODEL_ID,'researchOnly':True,'receipts':receipts}
    def report(self):
        rows=self.store.records();primary=[r for r in rows if r['primary'] and r['eligible'] and (r.get('commitReceipt') or {}).get('eligible')]
        groups=defaultdict(list)
        for r in primary:groups[r['cohortId']].append(r)
        cohorts=[]
        for key,rs in sorted(groups.items()):
            paired=[r for r in rs if r['state'] in ('won','lost') and r['challenger']['status']=='available'];y=[r['settlement']['outcome'] for r in paired]
            unique={}
            for r in sorted(paired,key=lambda r:r['predictedAt']):
                actual={s['id']:s for s in r['settlement']['legs']}
                for l,p,q in zip(r['legs'],r['baseline']['probabilities'],r['challenger']['legs']):
                    k=(l['gameId'],l['playerId'],l['metric'],l['threshold']);unique.setdefault(k,(p,q['probability'],int(actual[l['id']]['status']=='won')))
            values=list(unique.values());cohorts.append({'id':key,'cohort':rs[0]['cohort'],'primary':len(rs),'pairedSettled':len(paired),'games':len({l['gameId'] for r in paired for l in r['legs']}),'dates':len({r['slate'] for r in paired}),'ticketScores':{'baseline':scores([r['baseline']['probability'] for r in paired],y),'challenger':scores([r['challenger']['probability'] for r in paired],y)},'milestoneScores':{'baseline':scores([v[0] for v in values],[v[2] for v in values]),'challenger':scores([v[1] for v in values],[v[2] for v in values])}})
        return {'policyVersion':'exact-minutes-shadow-v1','databaseSeparateFromFrozenPilot':True,'modelId':MODEL_ID,'artifactSha256':getattr(self.model,'hash',None),'modelError':self.model_error,'snapshots':len(rows),'primary':len(primary),'states':dict(Counter(r['state'] for r in primary)),'supportedPrimary':sum(r['challenger']['status']=='available' for r in primary),'cohorts':cohorts,'settlement':self.settler.status(),'note':'Only newly generated exact-optimizer tickets are captured. No historical tickets are backfilled. Cash/bonus and optimizer/model versions are separate cohorts. Paired scores use identical supported settled primary tickets. Overlapping milestones and games are not independent; no superiority, significance, profit or automatic promotion claim.'}
