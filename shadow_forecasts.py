"""Durable prospective forecasts, immutable snapshots and exact-contract quotes."""
from contextlib import contextmanager
from itertools import islice
from datetime import datetime,timezone,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import copy
import json
import math
import os
import re
import sqlite3
import uuid

from betlog import instant, odds
from points import quote_is_fresh, milestone_allowed
from shadow_models import CORE, digest, source_hashes


def stamp():return datetime.now(timezone.utc)
def encode(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)
def day_at(now):return now.astimezone(ZoneInfo('America/Toronto')).date().isoformat()
def contract(leg):
    # Match the existing JS canonical serialization byte for byte.
    player_stat=json.dumps([leg['book'],str(leg['gameId']),str(leg['playerId']),leg['metric']],separators=(',',':'))
    return json.dumps([player_stat,leg['threshold']],separators=(',',':'))
def identity(legs):return json.dumps(sorted(contract(l) for l in legs),separators=(',',':'))
def number(value,low,high):
    if isinstance(value,bool) or not isinstance(value,(float,int)) or not math.isfinite(value) or not low<=value<=high:raise ValueError('Invalid numeric research input')
    return value


class Controls:
    def __init__(self):
        def integer(name,default,low,high):return max(low,min(high,int(os.getenv('COURTSIDE_SHADOW_'+name,str(default)))))
        self.sample=integer('SAMPLE',12,0,100)
        self.daily=integer('DAILY_LIMIT',10000,1,100000)
        self.settlement=integer('SETTLEMENT_SECONDS',180,60,86400)
        self.evaluation=integer('EVALUATION_SECONDS',60,10,86400)
        self.retention=integer('RETENTION_DAYS',0,0,36500)
    def json(self):return dict(self.__dict__)


class ShadowStore:
    def __init__(self,path,controls=None):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True);self.controls=controls or Controls()
        with self.connect() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''
            CREATE TABLE IF NOT EXISTS contexts(id TEXT PRIMARY KEY,created_at TEXT NOT NULL,payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS forecasts(
              id TEXT PRIMARY KEY,identity TEXT NOT NULL,book TEXT NOT NULL,slate TEXT NOT NULL,predicted_at TEXT NOT NULL,
              eligible INTEGER NOT NULL,is_primary INTEGER NOT NULL DEFAULT 0,payload TEXT NOT NULL,
              state TEXT NOT NULL DEFAULT 'pending',settlement TEXT NOT NULL DEFAULT '{}',checked_at TEXT);
            CREATE UNIQUE INDEX IF NOT EXISTS primary_ticket ON forecasts(identity,book,slate) WHERE is_primary=1;
            CREATE INDEX IF NOT EXISTS forecast_state ON forecasts(state,predicted_at);
            CREATE TABLE IF NOT EXISTS memberships(forecast_id TEXT NOT NULL,generation_id TEXT NOT NULL,group_name TEXT NOT NULL,
              mechanism TEXT NOT NULL,objective TEXT NOT NULL DEFAULT '',PRIMARY KEY(forecast_id,generation_id,group_name,objective));
            CREATE TABLE IF NOT EXISTS quotes(id TEXT PRIMARY KEY,identity TEXT NOT NULL,book TEXT NOT NULL,created_at TEXT NOT NULL,payload TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS quote_ticket ON quotes(identity,book,created_at);
            CREATE TABLE IF NOT EXISTS generations(id TEXT PRIMARY KEY,received_at TEXT NOT NULL,payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS settlement_events(id INTEGER PRIMARY KEY,forecast_id TEXT NOT NULL,at TEXT NOT NULL,payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS final_games(game_id TEXT PRIMARY KEY,checked_at TEXT NOT NULL,payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS pilot_commits(forecast_id TEXT PRIMARY KEY,committed_at TEXT NOT NULL,
              earliest_tipoff TEXT NOT NULL,eligible INTEGER NOT NULL,payload TEXT NOT NULL);
            ''')

    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path,timeout=20);db.row_factory=sqlite3.Row
        db.execute('PRAGMA busy_timeout=20000')
        try:
            with db:yield db
        finally:db.close()

    def context(self,payload,now=None):
        now=now or stamp();key=str(uuid.uuid4())
        payload={**payload,'createdAt':now.isoformat(),'codeHashes':payload.get('codeHashes') or source_hashes(),'schemaVersion':'shadow-context-v2' if payload.get('pilot') else 'shadow-context-v1'}
        with self.connect() as db:db.execute('INSERT INTO contexts VALUES(?,?,?)',(key,now.isoformat(),encode(payload)))
        return {'contextId':key,'capturedAt':now.isoformat(),'sampleLimit':self.controls.sample}

    def get_context(self,key):
        with self.connect() as db:r=db.execute('SELECT payload FROM contexts WHERE id=?',(key,)).fetchone()
        if not r:raise ValueError('Research context missing; generate again')
        return json.loads(r[0])

    def quote(self,data,now=None):
        now=now or stamp();legs=data.get('legs');book=data.get('book')
        if not isinstance(legs,list) or not 1<=len(legs)<=8:raise ValueError('A quote requires one to eight exact contracts')
        clean=[];seen=set()
        for l in legs:
            if l.get('book')!=book or book not in ('fanduel','bet365') or not re.fullmatch(r'\d{10}',str(l.get('gameId',''))) or not str(l.get('playerId','')).isdigit():raise ValueError('Invalid quote contract')
            if not milestone_allowed(l.get('metric'),l.get('threshold'),book):raise ValueError('Invalid quote milestone')
            key=(l['gameId'],str(l['playerId']),l['metric'])
            if key in seen:raise ValueError('Duplicate player/stat in quote')
            seen.add(key);clean.append({k:l[k] for k in ('book','gameId','playerId','metric','threshold')})
        american=number(float(data.get('american')), -10000000,10000000)
        if not american.is_integer():raise ValueError('American quote must be an integer')
        american=int(american);decimal=float(odds(american))
        stake=number(data.get('stake'),.01,10000);boost=number(data.get('boost'),0,10000)
        boosted=1+(decimal-1)*(1+boost/100)
        value={'identity':identity(clean),'book':book,'contracts':clean,'american':american,'decimal':decimal,
               'stake':stake,'boost':boost,'boostedDecimal':boosted,'boostedReturn':stake*boosted,
               'source':'user-entered sportsbook full-ticket quote; not provider-verified','receivedAt':now.isoformat()}
        # Distinct actual entry events have distinct server timestamps; no browser clock accepted.
        key=digest(value)
        with self.connect() as db:db.execute('INSERT OR IGNORE INTO quotes VALUES(?,?,?,?,?)',(key,value['identity'],book,now.isoformat(),encode(value)))
        return {'quoteId':key,**value}

    def archive(self,data,model,now=None,pilot=None,lease_owner=None):
        live_clock=now is None
        now=now or stamp();context=self.get_context(data.get('contextId'));received=now
        if context.get('pilot') and pilot is None:raise ValueError('Prospective pilot unavailable; cannot substitute legacy predictions')
        tickets=data.get('tickets');settings=data.get('settings',{})
        if not isinstance(tickets,list) or len(tickets)>30+self.controls.sample:raise ValueError('Too many shadow tickets')
        for k,low,high in (('stake',.01,10000),('returnGoal',.01,1e9),('boost',0,10000),('legCount',1,8)):
            number(settings.get(k),low,high)
        if int(settings['legCount'])!=settings['legCount']:raise ValueError('Invalid ticket size')
        if settings.get('book')!=context['book']:raise ValueError('Context sportsbook mismatch')
        collection=context.get('collection',{'origin':'manual','trigger':'legacy-context'})
        automatic=collection.get('origin')=='automated'
        generation_id=str(uuid.uuid4());snapshots=[];sample_count=0;rejected=0
        for submission in tickets:
            raw=submission.get('legs',[])
            if not isinstance(raw,list) or len(raw)!=settings['legCount']:raise ValueError('Only complete optimizer tickets may be collected')
            groups=set(submission.get('groups',[]));objectives=set(submission.get('objectives',[]))
            if not groups or not groups<={'displayed','objective','sample','quoted-slip','diversity'}:raise ValueError('Invalid sampling group')
            if 'diversity' in groups and not automatic:raise ValueError('Diversity group requires server-side automated research')
            if not objectives<={'hitProbability','hypotheticalExpectedProfit','conservative'}:raise ValueError('Invalid objective')
            if 'sample' in groups:
                sample_count+=1
                if sample_count>self.controls.sample:raise ValueError('Research sample exceeds configured cap')
            reasons=[];legs=[];seen=set()
            for request in raw:
                try:key=contract(request)
                except (KeyError,TypeError):raise ValueError('Malformed ticket contract')
                trusted=context['rows'].get(key)
                if not trusted:
                    reasons.append('contract_not_in_server_context');continue
                row=copy.deepcopy(trusted);row['key']=key;rec=row.get('recommendation',{})
                same_stat=(row['gameId'],str(row['playerId']),row['metric'])
                if same_stat in seen:reasons.append('duplicate_player_stat')
                seen.add(same_stat)
                if row['book']!=context['book'] or row['metric'] not in CORE:reasons.append('unsupported_contract')
                try:
                    if instant(row['startsAt'])<=now or row.get('gameStatus')!=1:reasons.append('game_started_or_unknown')
                except (KeyError,ValueError):reasons.append('start_time_missing')
                checked=row.get('checkedAt') or row.get('updatedAt')
                row['priceFresh']=quote_is_fresh(checked,now) and not row.get('priceStale') and not row.get('offerUnavailable')
                if not quote_is_fresh(checked,now) or row.get('priceStale'):reasons.append('stale_price')
                if row.get('offerUnavailable'):reasons.append('offer_unavailable')
                try:
                    decimal=number(row['decimal'],1.00001,100001);float(odds(row['american']))
                    p=number(rec['estimatedHit'],0,100)/100
                    if not 0<p<1:reasons.append('invalid_probability')
                    if any(request.get(k)!=row.get(k) for k in ('american','decimal','checkedAt','startsAt')) or any(request.get('recommendation',{}).get(k)!=rec.get(k) for k in ('estimatedHit','lower','upper','version')):reasons.append('browser_server_snapshot_mismatch')
                except (KeyError,ValueError,TypeError):reasons.append('invalid_probability_or_price');p=None
                if not rec.get('eligible') or rec.get('status')!='ready' or rec.get('asOfDate')!=context['slate']:reasons.append('model_ineligible')
                record=context['features'].get(key,{})
                if not record.get('valid'):reasons.append(record.get('reason','unverified_history'))
                legs.append(row)
            if len(legs)!=len(raw):reasons.append('incomplete_trusted_ticket')
            if context['slate']!=day_at(now) or (now-instant(context['createdAt'])).total_seconds()>900:reasons.append('context_expired')
            if context.get('scheduleStale'):reasons.append('schedule_stale')
            reasons=sorted(set(reasons));eligible=not reasons
            canonical=identity(raw)
            independent=math.prod(l['recommendation']['estimatedHit']/100 for l in legs) if len(legs)==len(raw) else None
            models=None
            if context.get('pilot') and pilot:
                models=pilot.predictions(legs,context,independent);dependency=models['B']
            else:
                try:dependency=model.predict(legs,context['features'])
                except Exception as e:dependency={'modelId':'historical-dependency-v1','status':'unavailable','probability':None,'inDomain':False,'reason':'model_evaluation_failed','detail':str(e)}
            # Scoring must actually finish before tipoff, not merely be enqueued before it.
            finished=stamp() if live_clock else now
            if any(instant(l['startsAt'])<=finished for l in legs):eligible=False;reasons=sorted(set(reasons+['prediction_finished_after_tipoff']))
            if automatic and not eligible:rejected+=1;continue
            quote=None
            if data.get('quoteId'):
                with self.connect() as db:q=db.execute('SELECT payload FROM quotes WHERE id=?',(str(data['quoteId']),)).fetchone()
                q=json.loads(q[0]) if q else None
                if q and q['identity']==canonical and q['book']==context['book'] and q['stake']==settings['stake'] and q['boost']==settings['boost'] and 0<=(now-instant(q['receivedAt'])).total_seconds()<=900 and all(instant(l['startsAt'])>instant(q['receivedAt']) for l in legs):quote=q
            product=math.prod(l['decimal'] for l in legs) if len(legs)==len(raw) else None
            hypothetical=None if product is None else settings['stake']*(1+(product-1)*(1+settings['boost']/100))
            payout={'individualPriceProduct':product,'hypothetical':True,'hypotheticalBoostedReturn':hypothetical,'actualQuote':quote}
            if quote:
                payout.update(breakEven=1/quote['boostedDecimal'],estimatedProfitIndependence=independent*quote['boostedReturn']-settings['stake'] if independent is not None else None,
                    estimatedProfitDependency=dependency['probability']*quote['boostedReturn']-settings['stake'] if dependency['probability'] is not None else None)
            payload={'schemaVersion':'shadow-forecast-v1','identity':canonical,'book':context['book'],'slate':context['slate'],
                     'settings':settings,'legs':legs,'eligibilityReasons':reasons,'eligible':eligible,'coverage':context['coverage'],
                     'scanComplete':context['scanComplete'],'independence':{'modelId':'independence-baseline-v1','probability':independent,
                     'assumptions':['Independent milestones using unchanged season-blend-v1 marginals.','Conditional on all selected players appearing.']},
                     'dependency':dependency,'payout':payout,'codeHashes':context['codeHashes'],'featureReferences':{l['key']:context['features'].get(l['key']) for l in legs},
                     'diagnosticRequest':raw if reasons else None,'warnings':['Research only; shadow tickets are not placed bets.','Individual-price products are hypothetical, not executable SGP quotes.'],
                     'search':data.get('search',{}),'samplingVersion':'deterministic-bottom-hash-complete-v1','collection':collection,
                     'diversityStructure':submission.get('diversityStructure') if automatic else None}
            if models:
                payload.update(schemaVersion='shadow-forecast-v2',pilot=context['pilot'],models=models,
                    expandedFeatureReferences={l['key']:context['expandedFeatures'].get(l['key']) for l in legs})
                if quote:
                    payout['estimatedProfitByModel']={k:m['probability']*quote['boostedReturn']-settings['stake'] if m['probability'] is not None else None for k,m in models.items()}
            key=digest(payload);payload['predictedAt']=finished.isoformat();payload['contextId']=data['contextId']
            if models:
                for prediction in models.values():prediction.update(predictedAt=payload['predictedAt'],contextId=data['contextId'])
            snapshots.append((key,payload,groups,objectives))
        result={'generationId':generation_id,'stored':0,'duplicates':0,'eligible':0,'unavailableDependency':0,'limited':0,'rejected':rejected,'warnings':[]}
        inserted_pilot=[];processed_pilot=[]
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            def fence():
                if not automatic:return
                lease=db.execute("SELECT owner,expires_at FROM research_lease WHERE name='scheduler'").fetchone()
                checked=stamp() if live_clock else now
                if not lease or lease['owner']!=lease_owner or lease['expires_at']<=checked.timestamp():raise ValueError('Automated research lease expired; no forecast committed')
                control=db.execute('SELECT * FROM research_control WHERE id=1').fetchone()
                if not control or control['config_id']!=collection['configVersion'] or not control['enabled'] and collection.get('trigger')!='manual':raise ValueError('Automated research configuration changed or disabled')
                if any(instant(l['startsAt'])<=checked+timedelta(seconds=5) for _,p,_,_ in snapshots for l in p['legs']):raise ValueError('Pregame commit deadline reached; automated batch discarded')
            fence()
            automatic_count=db.execute("SELECT count(*) FROM forecasts WHERE slate=? AND json_extract(payload,'$.collection.origin')='automated'",(context['slate'],)).fetchone()[0] if automatic else 0
            budget=collection.get('archiveBudget') if automatic else None
            if budget:
                from research_budget import usage
                used=usage(db,context['slate'],budget,context['book'])
                result['archiveBudget']=budget;result['reservationLimited']=0
            count=db.execute('SELECT count(*) FROM forecasts WHERE substr(predicted_at,1,10)=?',(received.date().isoformat(),)).fetchone()[0]
            for key,payload,groups,objectives in snapshots:
                exists=db.execute('SELECT eligible FROM forecasts WHERE id=?',(key,)).fetchone()
                if exists:result['duplicates']+=1
                elif budget and payload['identity'] in used['seen']:
                    result['duplicates']+=1;continue
                elif budget and (used['count']>=budget['limit'] or used['window']>=budget['bookWindowLimit'] or used['sizes'].get(str(settings['legCount']),0)>=budget['ticketSizeLimits'].get(str(settings['legCount']),0)):
                    result['limited']+=1;result['reservationLimited']+=1;continue
                elif count>=self.controls.daily or automatic and automatic_count>=collection['dailyArchiveLimit']:result['limited']+=1;continue
                else:
                    previous=db.execute('SELECT id,predicted_at FROM forecasts WHERE identity=? AND book=? AND slate=? AND is_primary=1',(payload['identity'],payload['book'],payload['slate'])).fetchone()
                    primary=not payload.get('pilot') and payload['eligible'] and (not previous or payload['predictedAt']<previous['predicted_at'])
                    if primary and previous:db.execute('UPDATE forecasts SET is_primary=0 WHERE id=?',(previous['id'],))
                    db.execute('INSERT INTO forecasts(id,identity,book,slate,predicted_at,eligible,is_primary,payload) VALUES(?,?,?,?,?,?,?,?)',
                        (key,payload['identity'],payload['book'],payload['slate'],payload['predictedAt'],int(payload['eligible']),int(bool(primary)),encode(payload)))
                    result['stored']+=1;count+=1
                    if automatic:automatic_count+=1
                    if budget:
                        used['seen'].add(payload['identity']);used['count']+=1;used['window']+=1
                        size=str(settings['legCount']);used['sizes'][size]=used['sizes'].get(size,0)+1
                    if payload.get('pilot'):inserted_pilot.append((key,payload))
                result['eligible']+=int(payload['eligible']);result['unavailableDependency']+=int(payload['dependency']['status']!='available')
                if payload.get('pilot'):processed_pilot.append((key,payload))
                for group in groups:
                    for objective in (objectives if group=='objective' else {''}):
                        db.execute('INSERT OR IGNORE INTO memberships VALUES(?,?,?,?,?)',(key,generation_id,group,'worker-reported '+payload['samplingVersion'],objective))
            if result.get('reservationLimited'):result['warnings'].append('Book/window/game reservation filled; capacity is preserved for other samples')
            if result['limited']>result.get('reservationLimited',0):result['warnings'].append('Daily archive cap reached; some tickets were not archived')
            db.execute('INSERT INTO generations VALUES(?,?,?)',(generation_id,received.isoformat(),encode(result)))
            fence()
        # The forecast transaction has committed and closed. A separate immutable
        # receipt proves that durable predictions existed before earliest tipoff.
        # Crash before receipt => excluded, never reconstruct a historical commit.
        committed=stamp() if live_clock else now
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            for key,payload in inserted_pilot:
                tip=min((instant(l['startsAt']) for l in payload['legs']),default=committed)
                pretip=payload['eligible'] and instant(payload['pilot']['collectionStartedAt'])<=instant(payload['predictedAt'])<=committed<tip
                receipt={'pilotId':payload['pilot']['pilotId'],'committedAt':committed.isoformat(),'earliestTipoff':tip.isoformat(),
                    'eligible':bool(pretip),'reason':None if pretip else 'not_committed_before_tipoff_or_ineligible'}
                db.execute('INSERT INTO pilot_commits VALUES(?,?,?,?,?)',(key,committed.isoformat(),tip.isoformat(),int(pretip),encode(receipt)))
                if pretip:
                    previous=db.execute('SELECT id,predicted_at FROM forecasts WHERE identity=? AND book=? AND slate=? AND is_primary=1',(payload['identity'],payload['book'],payload['slate'])).fetchone()
                    if not previous:db.execute('UPDATE forecasts SET is_primary=1 WHERE id=?',(key,))
                    elif db.execute('SELECT 1 FROM pilot_commits WHERE forecast_id=? AND eligible=1',(previous['id'],)).fetchone() and payload['predictedAt']<previous['predicted_at']:
                        db.execute('UPDATE forecasts SET is_primary=0 WHERE id=?',(previous['id'],));db.execute('UPDATE forecasts SET is_primary=1 WHERE id=?',(key,))
            for key,payload in processed_pilot:
                durable=db.execute('SELECT eligible FROM pilot_commits WHERE forecast_id=?',(key,)).fetchone()
                if payload['eligible'] and (not durable or not durable['eligible']):
                    result['eligible']-=1
                    warning='Pilot forecast lacks a verified pre-tipoff commit receipt; excluded from prospective evaluation'
                    if warning not in result['warnings']:result['warnings'].append(warning)
            db.execute('UPDATE generations SET payload=? WHERE id=?',(encode(result),generation_id))
        return result

    def records(self):
        with self.connect() as db:
            rows=db.execute('SELECT * FROM forecasts ORDER BY predicted_at,id').fetchall()
            members=db.execute('SELECT forecast_id,group_name,objective FROM memberships').fetchall()
            # Frozen read-only audit/research copies predate this additive table.
            has_commits=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pilot_commits'").fetchone()
            commits={r['forecast_id']:json.loads(r['payload']) for r in db.execute('SELECT * FROM pilot_commits')} if has_commits else {}
        membership={}
        for r in members:
            item=membership.setdefault(r['forecast_id'],{'groups':set(),'objectives':set()});item['groups'].add(r['group_name'])
            if r['objective']:item['objectives'].add(r['objective'])
        return [{**json.loads(r['payload']),'id':r['id'],'primary':bool(r['is_primary']),'state':r['state'],
                 'settlement':json.loads(r['settlement']),'checkedAt':r['checked_at'],
                 'commitReceipt':commits.get(r['id']),
                 **{k:sorted(v) for k,v in membership.get(r['id'],{'groups':set(),'objectives':set()}).items()}} for r in rows]

    def settlement_records(self):
        # Settlement needs identities, legs and prior state, not the embedded
        # models, membership history or pilot receipts used by report evaluation.
        with self.connect() as db:
            return [{'id':r['id'],'eligible':bool(r['eligible']),'state':r['state'],
                     'predictedAt':r['predicted_at'],'checkedAt':r['checked_at'],'legs':json.loads(r['legs'])}
                    for r in db.execute("SELECT id,eligible,state,predicted_at,checked_at,json_extract(payload,'$.legs') AS legs FROM forecasts WHERE eligible=1 ORDER BY predicted_at,id")]

    def save_settlement(self,key,value,now=None):
        self.save_settlements([(key,value)],now)

    def save_settlements(self,items,now=None):
        """Commit bounded chunks, preserving every correction and source time.

        SQLite durability is unchanged. Releasing the writer between chunks
        gives collection/lease writes an opportunity to proceed. A failed chunk
        rolls back; earlier committed chunks remain safe to retry.
        """
        at=(now or stamp()).isoformat()
        def meaningful(v):
            if isinstance(v,dict):return {k:meaningful(x) for k,x in v.items() if k not in ('checkedAt','sourceAt')}
            if isinstance(v,list):return [meaningful(x) for x in v]
            return v
        iterator=iter(items)
        while chunk:=list(islice(iterator,32)):
            prepared=[(key,value['status'],encode(value),meaningful(value)) for key,value in chunk]
            with self.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                for key,status,payload,signature in prepared:
                    row=db.execute('SELECT settlement FROM forecasts WHERE id=?',(key,)).fetchone()
                    if not row:continue
                    if meaningful(json.loads(row[0]))!=signature:
                        db.execute('INSERT INTO settlement_events(forecast_id,at,payload) VALUES(?,?,?)',(key,at,payload))
                    db.execute('UPDATE forecasts SET state=?,settlement=?,checked_at=? WHERE id=?',(status,payload,at,key))

    def cached_game(self,game_id):
        with self.connect() as db:r=db.execute('SELECT payload FROM final_games WHERE game_id=?',(game_id,)).fetchone()
        return json.loads(r[0]) if r else None

    def save_game(self,game,now=None):
        if game.get('status')!=3:return
        with self.connect() as db:db.execute('INSERT INTO final_games VALUES(?,?,?) ON CONFLICT(game_id) DO UPDATE SET checked_at=excluded.checked_at,payload=excluded.payload',(game['id'],(now or stamp()).isoformat(),encode(game)))

    def maintain(self,now=None):
        """Opt-in pruning never removes primary forecasts, quote or settlement evidence."""
        if not self.controls.retention:return 0
        cutoff=((now or stamp())-timedelta(days=self.controls.retention)).isoformat()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            keys=[r[0] for r in db.execute("SELECT id FROM forecasts WHERE is_primary=0 AND eligible=0 AND predicted_at<? AND id NOT IN(SELECT forecast_id FROM settlement_events)",(cutoff,))]
            for key in keys:
                db.execute('DELETE FROM memberships WHERE forecast_id=?',(key,));db.execute('DELETE FROM forecasts WHERE id=?',(key,))
        return len(keys)
