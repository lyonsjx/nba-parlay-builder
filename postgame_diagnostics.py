"""Research-only postgame analysis. Read-only sources, revisioned derived records.

No inference, market retrieval, wager placement, settlement write or model loading.
"""
from pathlib import Path
from datetime import datetime, timezone, timedelta
from collections import Counter, defaultdict
import hashlib, json, math, re, sqlite3, time
from types import SimpleNamespace
from model_registry import connection, encode
from model_health import read_db, ModelHealth, normalized
from model_health_metrics import day
from shadow_settlement import settle
from shadow_forecasts import identity as quote_identity
from shadow_pilot_evaluation import overlap_blocks, interval
from sgp_feedback import ticket_id
from betlog import instant, odds
from bet_accounting import financial_record

VERSION='postgame-diagnostics-v1'
IMPLEMENTATION_SHA=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
BINS=((0,.7),(.7,.8),(.8,.9),(.9,.95),(.95,1.0000001))
VOLATILE={'checkedAt','sourceAt','lastCheckedAt','shadowCheckedAt','fetchedAt','cached','stale','warning','generatedAt'}
TERMINAL={'won','lost','void','refunded','cashout','review','ungradable','review_required','awaiting_data'}

def utc():return datetime.now(timezone.utc)
def number(v):return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)
def digest(v):return hashlib.sha256(encode(v).encode()).hexdigest()
def meaningful(v):
    if isinstance(v,dict):return {k:meaningful(x) for k,x in v.items() if k not in VOLATILE}
    if isinstance(v,list):return [meaningful(x) for x in v]
    return v
def contract(l):return tuple(str(l.get(k,'')) for k in ('gameId','playerId','metric','threshold'))
def family(legs):return digest(sorted(contract(l) for l in legs))
def before(at,tip):
    try:return instant(at)<instant(tip)
    except (ValueError,TypeError):return False
def minutes(v):
    if number(v):return v if 0<=v<=100 else None
    v=str(v or '')
    m=re.fullmatch(r'(\d+):(\d+(?:\.\d+)?)',v)
    if m:return float(m[1])+float(m[2])/60
    m=re.fullmatch(r'PT(?:(\d+(?:\.\d+)?)M)?(?:(\d+(?:\.\d+)?)S)?',v)
    if m and any(m.groups()):return float(m[1] or 0)+float(m[2] or 0)/60
    return None

def pregame(row,at):
    rec=row.get('recommendation') or {};p=rec.get('estimatedHit')
    return (before(at,row.get('startsAt')) and row.get('gameStatus',1)==1 and rec.get('eligible') is True
            and rec.get('status')=='ready' and number(p) and 0<p<100 and rec.get('asOfDate')==day(at))

def compact_payload(p):
    """Discard bulky fitted feature vectors, never calculate new forecasts."""
    keys=('schemaVersion','identity','book','slate','predictedAt','capturedAt','eligible','settings','legs','pilot','models','independence','dependency','payout','codeHashes','cohort','cohortId','baseline','challenger','selection')
    out={k:p[k] for k in keys if k in p}
    for k in ('models',):
        if k in out:out[k]={a:{b:c for b,c in v.items() if b not in ('featureVector','featureNames','modelLegs')} for a,v in out[k].items()}
    return out

class Sources:
    def __init__(self,root,paths=None,cache_path=None):
        self.root=Path(root);self.paths={k:self.root/'data'/v for k,v in {'wager':'bets.sqlite3','pilot':'shadow_forecasts.sqlite3','exact':'exact_shadow.sqlite3','individual':'forecasts.sqlite3','compatibility':'sgp_compatibility.sqlite3'}.items()};self.paths.update(paths or {});self.cache_path=Path(cache_path) if cache_path else None;self._minutes=None;self._games={};self._inventory={}
    def reset(self):self._minutes=None;self._games={};self._inventory={}
    def read(self,kind,sql,args=()):return read_db(self.paths[kind],sql,args)
    def source(self,kind,key):
        rows=self.read(kind,'SELECT * FROM '+('bets' if kind=='wager' else 'forecasts')+' WHERE id=?',(key,))
        if not rows:return None
        r=dict(rows[0]);r['payload']=json.loads(r['payload']);r['settlement']=json.loads(r['settlement']);r['kind']=kind;r['sourceId']=key
        if kind!='wager':
            receipt=self.read(kind,'SELECT payload FROM pilot_commits WHERE forecast_id=?',(key,));r['receipt']=json.loads(receipt[0][0]) if receipt else None
        return r
    def final(self,gid):
        if gid not in self._games:
            boxes=[]
            # Reuse the existing final-cache reader. This never invokes its loader.
            for kind in ('pilot','exact'):
                b=ModelHealth.cached_result(SimpleNamespace(shadow_path=self.paths[kind],root=self.root),gid)
                if b and b.get('id')==gid and b.get('status')==3:boxes.append(b)
            self._games[gid]=max(boxes,key=lambda b:b.get('fetchedAt','')) if boxes else None
        return self._games[gid]
    def game_context(self,gid):
        box=self.final(gid) or {};out={'phase':'postgame observations','source':box.get('source','NBA Stats final cache'),'pace':None,'teamShooting':None,'score':None,'margin':None,'limitations':['Final possession counts and team shooting aggregates are absent from the normalized settlement cache. No pace or shooting values are inferred.']}
        # Existing schedule cache carries final scores. Never use a current roster
        # to assign historical player/team statistics.
        for path in sorted([* (self.root/'.cache/nba').glob('schedule_*.json'),* (self.root/'.cache/nba').glob('tonight_*.json')],reverse=True)[:120]:
            try:
                data=json.loads(path.read_text());g=next((g for g in data.get('games',[]) if str(g.get('id'))==gid and g.get('status')==3),None)
            except (OSError,ValueError,TypeError):continue
            if g:
                a,h=g.get('away',{}),g.get('home',{});x,y=a.get('score'),h.get('score')
                if number(x) and number(y):out.update(score={'away':a.get('abbreviation'),'home':h.get('abbreviation'),'awayPoints':x,'homePoints':y},margin=abs(x-y),scheduleSource=data.get('source','Existing NBA schedule cache'))
                break
        return out
    def inventory(self,gid,book):
        key=(gid,book)
        if key not in self._inventory:
            # Immutable source rows may be appended, never rewritten. Cache the
            # verified earliest snapshots in our derived DB across worker runs.
            # A changed row cursor/count or implementation invalidates the cache.
            marker=self.read('individual','SELECT count(*) AS n,max(rowid) AS top FROM forecasts WHERE game_id=? AND book=?',key)
            signature=digest([dict(marker[0]) if marker else None,IMPLEMENTATION_SHA])
            cached=read_db(self.cache_path,'SELECT payload FROM pg_inventory WHERE game_id=? AND book=? AND signature=?',(*key,signature)) if self.cache_path else []
            if cached:
                self._inventory[key]=json.loads(cached[0][0]);return self._inventory[key]
            # Earliest capture per contract/model; SQL reads only the selected
            # payloads. Repeated browser snapshots are not additional evidence.
            rows=self.read('individual','''SELECT * FROM (SELECT *,row_number() OVER (PARTITION BY player_id,metric,threshold,model_version ORDER BY recorded_at,id) AS choice FROM forecasts WHERE game_id=? AND book=?) WHERE choice=1 ORDER BY recorded_at,id''',key)
            out=[]
            for raw in rows:
                try:
                    normalized(raw)  # Existing strict pregame/contract/probability validator.
                    l=json.loads(raw['snapshot_json']);l.setdefault('id',raw['id']);at=raw['recorded_at']
                    if pregame(l,at):out.append({'leg':l,'at':at,'id':raw['id'],'modelVersion':raw['model_version'],'sourceHash':l.get('modelCodeSha256')})
                except (ValueError,KeyError,TypeError):continue
            self._inventory[key]=out
            if self.cache_path:
                with connection(self.cache_path) as db:db.execute('INSERT INTO pg_inventory VALUES(?,?,?,?) ON CONFLICT(game_id,book) DO UPDATE SET signature=excluded.signature,payload=excluded.payload',(*key,signature,encode(out)))
        return self._inventory[key]
    def forecast(self,l,cutoff):
        matches=[r for r in self.inventory(l['gameId'],l['book']) if contract(r['leg'])==contract(l) and instant(r['at'])<=instant(cutoff)]
        return matches[0] if matches else None
    def archived_minutes(self,l,cutoff):
        if self._minutes is None:self._minutes={}
        key=(l.get('book'),l['gameId'])
        if key not in self._minutes:
            found=defaultdict(list)
            # Read only this game's lean archived fields. Never load every
            # historical model feature vector into the unattended worker.
            rows=self.read('exact',"""SELECT f.id AS forecast_id,json_extract(f.payload,'$.predictedAt') AS predicted_at,
                json_extract(f.payload,'$.legs') AS legs,json_extract(f.payload,'$.challenger.legs') AS minute_rows,c.payload AS receipt
                FROM forecasts f JOIN pilot_commits c ON c.forecast_id=f.id WHERE f.eligible=1 AND c.eligible=1 AND f.book=?
                AND EXISTS (SELECT 1 FROM json_each(f.payload,'$.legs') x WHERE json_extract(x.value,'$.gameId')=?)
                ORDER BY f.predicted_at LIMIT 5000""",key)
            for raw in rows:
                c=json.loads(raw['receipt']);at=raw['predicted_at'];legs=json.loads(raw['legs'] or '[]')
                if not legs or not all(before(at,x.get('startsAt')) and before(c.get('committedAt'),x.get('startsAt')) for x in legs):continue
                if not c.get('eligible') or instant(c['committedAt'])<instant(at):continue
                by={v.get('legId'):v for v in json.loads(raw['minute_rows'] or '[]')}
                for x in legs:
                    f=by.get(x['id'],{});ctx=f.get('context',{})
                    if f.get('status')=='available' and number(ctx.get('projectedMinutes')):
                        found[contract(x)].append({'available':True,'predictedAt':at,'committedAt':c['committedAt'],'forecastId':raw['forecast_id'],'modelId':f.get('modelId'),'projected':ctx['projectedMinutes'],'sd':ctx.get('minutesSD'),'roleChanged':ctx.get('roleChanged'),'roleAppearances':ctx.get('roleAppearances'),'conditionalOnAppearance':True})
            self._minutes[key]=found
        valid=[x for x in self._minutes[key].get(contract(l),[]) if instant(x['predictedAt'])<=instant(cutoff)]
        return valid[0] if valid else {'available':False,'reason':'Pregame minutes projection unavailable.'}
    def quote(self,p,legs,kind):
        if kind=='wager' and p.get('quotedAmerican') is not None:return {'american':p['quotedAmerican'],'source':'User-entered exact ticket quote','observedAt':p.get('quoteObservation',{}).get('observedAt'),'timeVerified':bool(p.get('quoteObservation',{}).get('observedAt'))}
        q=(p.get('payout') or {}).get('actualQuote')
        if q:return {'american':q.get('american',q.get('quotedAmerican')),'source':'Archived exact quote','observedAt':q.get('receivedAt',q.get('observedAt'))}
        # Legacy manual exact-ticket quotes live outside forecast payloads.
        # A matching contract entry is context, never proof of wager placement.
        identity=quote_identity(legs)
        for source_kind in ((kind,) if kind!='wager' else ('pilot','exact')):
            archived=self.read(source_kind,'SELECT id,payload FROM quotes WHERE identity=? AND book=? ORDER BY created_at,id',(identity,legs[0]['book']))
            for raw in archived:
                q=json.loads(raw['payload'])
                if not number(q.get('american')):continue
                return {'american':q['american'],'source':'Archived manual exact-contract quote entry; generation/placement link unverified','observedAt':q.get('receivedAt'),'quoteId':raw['id'],'quoteArchive':source_kind,'entryStake':q.get('stake'),'entryBoostPercent':q.get('boost'),'entryPotentialReturn':q.get('boostedReturn'),'placementVerified':False,'providerVerified':False}
        games={l['gameId'] for l in legs}
        if len(games)!=1:return None
        rows=self.read('compatibility','SELECT payload FROM observations WHERE book=? AND game_id=? ORDER BY observed_at,recorded_at',(legs[0]['book'],legs[0]['gameId']));obs=[json.loads(r[0]) for r in rows];superseded={r.get('supersedes') for r in obs if r.get('supersedes')};key=ticket_id(legs)
        matched=[r for r in obs if r.get('id') not in superseded and r.get('ticketId')==key and r.get('scope')=='ticket']
        if not matched or any(r.get('status')=='rejected' for r in matched):return None
        for r in reversed(matched):
            q=r.get('quote') or {}
            if r.get('status')=='accepted' and q.get('allLegsAccepted') and number(q.get('american')):
                return {'american':q['american'],'observedAt':r.get('observedAt'),'source':'Manual exact-ticket compatibility observation','observationId':r['id']}
        return None

def forecast_evidence(l,p,raw,sources,cutoff):
    kind=raw['kind'];rec=l.get('recommendation') or {};at=p.get('predictedAt');receipt=raw.get('receipt')
    own=(kind!='wager' and p.get('eligible') is True and pregame(l,at) and receipt and receipt.get('eligible') and before(receipt.get('committedAt'),l['startsAt']) and instant(at)<=instant(receipt['committedAt']))
    if own:
        policy=p.get('codeHashes',{}).get('recommendations.py') or p.get('cohort',{}).get('sourceHashes',{}).get('recommendations.py')
        return {'available':True,'probability':rec['estimatedHit']/100,'at':at,'source':'Durably archived ticket forecast','sourceId':raw['sourceId'],'modelVersion':rec.get('version'),'sourceHash':policy,'recommendation':rec,'atWagerTime':None}
    f=sources.forecast(l,cutoff)
    if f:
        return {'available':True,'probability':f['leg']['recommendation']['estimatedHit']/100,'at':f['at'],'source':'Earliest matching individual pregame archive; not a forecast logged with this wager' if kind=='wager' else 'Matching individual pregame archive; ticket forecast receipt unavailable','sourceId':f['id'],'modelVersion':f['modelVersion'],'sourceHash':f['sourceHash'],'recommendation':f['leg']['recommendation'],'atWagerTime':(instant(f['at'])<=instant(raw['created_at'])) if kind=='wager' and not p.get('placedOn') else None}
    return {'available':False,'probability':None,'source':None,'modelVersion':None,'recommendation':{},'reason':'No verified pregame probability for this exact contract.'}

def build_record(raw,sources):
    p=raw['payload'];legs=p.get('legs',[]);kind=raw['kind'];at=raw.get('created_at') if kind=='wager' else p.get('predictedAt');tip=min((l['startsAt'] for l in legs),default=at)
    cutoff=min(instant(at),instant(tip)).isoformat();old=raw['settlement'];games={l['gameId']:sources.final(l['gameId']) for l in legs};graded=settle(legs,games) if all(games.values()) else None
    results={r['id']:r for r in (graded or old).get('legs',[])};out=[];issues=[]
    for leg in legs:
        l={**leg,'book':leg.get('book',p.get('book','fanduel'))};r=results.get(l['id'],{});actual=r.get('actual');state=r.get('status','awaiting_data');verified=bool(graded) or (state in ('won','lost') and (r.get('gameStatus')==3 or old.get('allGamesFinal') is True))
        valid=verified and state in ('won','lost') and number(actual) and actual>=0 and int(actual)==actual
        if valid and (actual>=l['threshold'])!=(state=='won'):valid=False;issues.append('Recorded grade disagrees with actual statistic: '+l['id'])
        if not valid:actual=None;state=state if state not in ('won','lost') else 'awaiting_data'
        evidence=forecast_evidence(l,p,raw,sources,cutoff);rec=evidence['recommendation'];
        if not l.get('team') and evidence['available']:
            captured=sources.forecast(l,cutoff)
            if captured:l['team']=captured['leg'].get('team')
        box=games.get(l['gameId']) or {};player=box.get('players',{}).get(str(l.get('playerId'))) or {};mins=minutes(player.get('statistics',{}).get('minutes')) if player.get('played') is True else None
        projected=sources.archived_minutes(l,cutoff);error=mins-projected['projected'] if mins is not None and projected['available'] else None;context=[]
        if error is not None and abs(error)>=max(5,.2*projected['projected']):context.append('Substantially fewer minutes than archived projection' if error<0 else 'Substantially more minutes than archived projection')
        if rec.get('roleChanged') is True:context.append('Pregame role-change indicator')
        flags=rec.get('flags') or [];team_changed=any('team' in str(x).lower() and ('changed' in str(x).lower() or 'another team' in str(x).lower()) for x in flags) if evidence['available'] else None
        if team_changed:context.append('Pregame team-change indicator')
        effective=rec.get('effectiveGames')
        if number(effective) and effective<10:context.append('Limited historical evidence: under 10 effective appearances')
        if projected['available'] and number(projected.get('sd')) and projected['projected']>0 and projected['sd']/projected['projected']>.25:context.append('High archived minutes variability')
        classification='Potential contextual miss' if state=='lost' and error is not None and context and abs(error)>=max(5,.2*projected['projected']) else 'Expected statistical variation' if evidence['available'] and valid else 'Insufficient evidence'
        label=str(l.get('gameLabel',''));match=re.fullmatch(r'([A-Z]{2,4})\s*@\s*([A-Z]{2,4})',label);opponent=None
        if match and l.get('team') in match.groups():opponent=match[2] if l['team']==match[1] else match[1]
        try:break_even=1/float(l.get('decimal') or odds(l.get('american')))
        except (ValueError,TypeError):break_even=None
        row={k:l.get(k) for k in ('id','gameId','gameLabel','startsAt','playerId','name','team','metric','threshold','american','book')}
        row.update(opponent=opponent,date=day(l['startsAt']),status=state,actual=actual,hit=int(state=='won') if valid else None,shortfall=l['threshold']-actual if valid and state=='lost' else 0 if valid else None,shortfallUnit=l['metric'],normalizedShortfall=None,normalizationReason='No archived full predictive/stat-scale distribution; binary milestone probability does not imply one.',tailProbability=None,
                   probability=evidence['probability'],forecast={k:v for k,v in evidence.items() if k!='recommendation'},historical={'prior':rec.get('prior'),'current':rec.get('current'),'recent':rec.get('recent'),'priorWeight':rec.get('priorWeight'),'currentWeight':rec.get('currentWeight'),'effectiveGames':effective},evidence=rec.get('evidence','unknown'),modelVersion=evidence.get('modelVersion'),modelSourceHash=evidence.get('sourceHash'),breakEven=break_even,roleChanged=rec.get('roleChanged'),teamChanged=team_changed,
                   minutes={'pregame':projected,'actual':mins,'errorActualMinusProjected':error,'recentAverage':rec.get('currentMinutes'),'previousSeasonAverage':rec.get('priorMinutes'),'currentSeasonAverage':None,'historicalAveragesLabel':'Archived descriptive context, not a minutes forecast'},contextFlags=context,diagnosis={'classification':classification,'note':'One binary miss alone cannot identify a model defect; contextual associations are not causal explanations.'},resultSource=r.get('source','NBA Stats final cache' if graded else None))
        out.append(row)
    won=sum(l['status']=='won' for l in out);lost=sum(l['status']=='lost' for l in out);fully=len(out)>0 and won+lost==len(out);nba='won' if fully and not lost else 'lost' if fully else 'ungradable' if any(l['status'] in ('ungradable','review','review_required') for l in out) else 'awaiting_data'
    if kind=='wager':primary=not bool(raw.get('archived'));archived=bool(raw.get('archived'))
    else:primary=bool(raw.get('is_primary'));archived=False
    probabilities={};receipt=raw.get('receipt') or {};durable=bool(receipt.get('eligible')) and all(before(receipt.get('committedAt'),l['startsAt']) and before(p.get('predictedAt'),l['startsAt']) for l in legs)
    if kind!='wager' and durable:
        for key,v in {'independence':p.get('independence',p.get('baseline')),'dependency':p.get('dependency'),**p.get('models',{})}.items():
            if isinstance(v,dict) and number(v.get('probability')) and 0<=v['probability']<=1:probabilities[key]={'probability':v['probability'],'modelId':v.get('modelId'),'source':'Archived before tipoff'}
        c=p.get('challenger',{})
        if c.get('status')=='available' and number(c.get('probability')):probabilities['minutes-challenger']={'probability':c['probability'],'modelId':c.get('modelId'),'source':'Archived before tipoff'}
    independent=math.prod(l['probability'] for l in out) if out and all(l['probability'] is not None for l in out) else None
    cash=financial_record({**p,'settlement':old}) if kind=='wager' else None
    confirmed=bool(cash and cash['confirmed'])
    date=max((day(l['startsAt']) for l in legs),default=day(at));key=digest([kind,raw['sourceId']]);quote=sources.quote(p,legs,kind)
    record={'schemaVersion':VERSION,'implementationSha256':IMPLEMENTATION_SHA,'id':key,'kind':kind,'sourceId':raw['sourceId'],'family':family(legs),'book':p.get('book',legs[0].get('book') if legs else None),'date':date,'createdAt':at,'archived':archived,'primary':primary,'researchOnly':kind!='wager','gameIds':sorted(games),'gameLabel':' · '.join(dict.fromkeys(l.get('gameLabel',l['gameId']) for l in legs)),'outcome':nba,'storedSettlementStatus':old.get('status',raw.get('state')),'allLegsGradable':fully,'legs':out,'legCount':len(out),'wonLegs':won,'missedLegs':lost,'nearMiss':lost if fully and lost in (1,2) else None,'uniquePlayers':len({l['playerId'] for l in legs}),'metrics':sorted({l['metric'] for l in legs}),'stake':p.get('stake') if kind=='wager' else None,'funding':p.get('funding','cash') if kind=='wager' else p.get('settings',{}).get('funding'),'researchStake':p.get('settings',{}).get('stake') if kind!='wager' else None,'boostPercent':p.get('boostPercent',0) if kind=='wager' else p.get('settings',{}).get('boost',0),'quote':quote,'quotedPotentialReturn':p.get('potentialReturn') if kind=='wager' and p.get('priceSource')=='quote' else (p.get('payout',{}).get('actualQuote') or {}).get('boostedReturn'),'confirmedPayout':cash['actualReturnedCents']/100 if confirmed else None,'confirmedProfit':cash['actualNetCents']/100 if confirmed else None,'payoutStatus':'User-reported sportsbook settlement; confirmed subset only' if confirmed else 'Actual payout not confirmed; calculated/potential returns are excluded','archivedJointProbabilities':probabilities,'independenceFromArchivedMarginals':independent,'independenceNote':'Postgame product of verified archived marginal estimates, assuming independence; not a new forecast or executable price.','games':[{'gameId':gid,**sources.game_context(gid)} for gid in games],'issues':issues,'captureDurableBeforeTipoff':durable if kind!='wager' else None}
    record['counterfactuals']=counterfactuals(record,sources,cutoff)
    return record

def counterfactuals(record,sources,cutoff):
    out=[]
    for missed in [l for l in record['legs'] if l['status']=='lost']:
        candidates=[]
        for r in sources.inventory(missed['gameId'],missed['book']):
            l=r['leg']
            if instant(r['at'])>instant(cutoff) or l['playerId']!=missed['playerId'] or l['metric']!=missed['metric'] or contract(l)==contract(missed) or l.get('american') is None or l.get('decimal') is None:continue
            if missed.get('modelVersion') and r['modelVersion']!=missed['modelVersion']:continue
            if not number(l['decimal']) or l['decimal']<=1:continue
            candidates.append(r)
        # Freeze the choice on pregame probability/threshold/id before looking at
        # the final result. Never search the final outcomes for a winning ticket.
        candidates.sort(key=lambda r:(-r['leg']['recommendation']['estimatedHit'],r['leg']['threshold'],r['id']))
        if not candidates:out.append({'replaces':missed['id'],'status':'unavailable','reason':'No eligible pregame archived alternative with a recorded individual price.'});continue
        c=candidates[0];l=c['leg'];box=sources.final(l['gameId']);g=settle([l],{l['gameId']:box})['legs'][0] if box else {};other=[r for r in record['legs'] if r['id']!=missed['id']];gradable=all(r['hit'] is not None for r in other) and g.get('status') in ('won','lost');p=c['leg']['recommendation']['estimatedHit']/100
        out.append({'replaces':missed['id'],'status':'hindsight-only','selectionPolicy':'Highest archived pregame probability, then lower threshold and forecast ID; outcome-blind choice','alternative':{k:l.get(k) for k in ('name','playerId','metric','threshold','american')},'forecastId':c['id'],'capturedAt':c['at'],'probability':p,'originalProbability':missed['probability'],'actual':g.get('actual'),'wouldTicketWin':bool(all(r['hit'] for r in other) and g.get('status')=='won') if gradable else None,'independenceProbability':p*math.prod(r['probability'] for r in other) if all(r['probability'] is not None for r in other) else None,'actualSGPQuote':None,'payout':None,'note':'Retrospective outcome check, not evidence of an avoidable optimizer error. Full-ticket compatibility and alternative SGP price are unknown.'})
    return out

def stats(rows,labels=None):
    n=len(rows);pred=sum(r['p'] for r in rows)/n if n else None;obs=sum(r['y'] for r in rows)/n if n else None
    out={'n':n,'predicted':pred,'observed':obs,'calibrationDifference':obs-pred if n else None,'brier':sum((r['p']-r['y'])**2 for r in rows)/n if n else None,'logLoss':-sum(math.log(max(1e-12,r['p'] if r['y'] else 1-r['p'])) for r in rows)/n if n else None,'games':len({l['gameId'] for r in rows for l in r['legs']}),'dates':len({day(l['startsAt']) for r in rows for l in r['legs']}),'blocks':len({labels[r['id']] for r in rows}) if labels else 0}
    ci=interval(rows,[r['y']-r['p'] for r in rows],labels or {},repetitions=1000) if n else {'status':'insufficient evidence','lower':None,'upper':None,'blocks':0}
    out['calibrationInterval']=ci;out['potentialCalibrationIssue']=bool(ci.get('upper') is not None and ci['upper']<0);return out

def calibration(records):
    # Model policies stay separate. The same contract across books/tickets is
    # counted once, then a pre-outcome representative nearest 80% is selected.
    unique={};total=0
    for t in sorted(records,key=lambda t:(t['createdAt'],t['id'])):
        if t['archived'] or not t['primary']:continue
        for l in t['legs']:
            if l['hit'] is None or l['probability'] is None:continue
            total+=1;policy=(l['modelVersion'],l.get('modelSourceHash') or 'unrecorded-source');k=(*contract(l),policy)
            at=l['forecast']['at'];row={'id':digest(k),'p':l['probability'],'y':l['hit'],'legs':[l],'policy':' / '.join(str(x) for x in policy),'metric':l['metric'],'threshold':l['threshold'],'evidence':l['evidence'],'roleChanged':l['roleChanged'],'teamChanged':l['teamChanged'],'minutesBand':'unknown' if not l['minutes']['pregame']['available'] else '<20' if l['minutes']['pregame']['projected']<20 else '20–30' if l['minutes']['pregame']['projected']<30 else '30+','samePlayerMultiStat':t['uniquePlayers']<t['legCount'],'at':at}
            if k not in unique or (at,l['forecast']['sourceId'])<(unique[k]['at'],unique[k]['legs'][0]['forecast']['sourceId']):unique[k]=row
    representatives={}
    for r in unique.values():
        l=r['legs'][0];key=(l['gameId'],l['playerId'],l['metric'],r['policy']);rank=(abs(r['p']-.8),r['threshold'],r['at'],r['id'])
        if key not in representatives or rank<representatives[key][0]:representatives[key]=(rank,r)
    rows=[v[1] for v in representatives.values()];labels=overlap_blocks(rows) if rows else {};groups=defaultdict(list)
    for r in rows:groups[r['policy']].append(r)
    cohorts=[]
    for policy,rs in sorted(groups.items()):
        parts={}
        for field in ('metric','evidence','roleChanged','teamChanged','minutesBand','samePlayerMultiStat','threshold'):
            by=defaultdict(list)
            for r in rs:by[str(r[field])].append(r)
            parts[field]={k:stats(v,labels) for k,v in sorted(by.items())}
        cohorts.append({'policy':policy,'overall':stats(rs,labels),'bins':[{'from':lo,'to':min(1,hi),**stats([r for r in rs if lo<=r['p']<hi],labels)} for lo,hi in BINS],'breakdowns':parts})
    return {'policy':'Earliest verified contract across repeated tickets/books; nearest-80% representative per player/game/stat/model chosen before outcome. All thresholds are descriptive only.','scoredTicketLegReferences':total,'distinctContracts':len(unique),'representatives':len(rows),'deduplicatedReferences':total-len(unique),'cohorts':cohorts,'allThresholdDescriptive':{'n':len(unique),'note':'Nested thresholds share a result and are not independent trials.'},'uncertainty':'Paired residuals grouped using existing two-week blocks unioned by shared players, games and dates; fewer than 30 observations or six effective blocks suppress intervals. Exploratory cohorts do not authorize model changes.'}

def exposure(records):
    groups=defaultdict(list)
    for t in records:
        if not t['archived'] and t['primary']:groups[(t['kind'],t['date'])].append(t)
    result=[]
    for (kind,date),ts in sorted(groups.items()):
        def counts(key,label=None):
            seen=defaultdict(set);failed=defaultdict(set);names={};risk=defaultdict(dict)
            for t in ts:
                for l in t['legs']:
                    k=key(l)
                    if k is None:continue
                    names[k]=label(l) if label else l['name'] if key.__name__=='player' else k;seen[k].add(t['id'])
                    if l['hit']==0:failed[k].add(t['id'])
                    if l['probability'] is not None:risk[k].setdefault(contract(l),1-l['probability'])
            return [{'key':k,'label':names[k],'tickets':len(v),'ticketIds':sorted(v),'missAffectedTickets':len(failed[k]),'marginalExpectedMissMass':sum(risk[k].values())} for k,v in sorted(seen.items(),key=lambda x:(-len(x[1]),str(x[0]))) if len(v)>1]
        def player(l):return str(l['playerId']) if l.get('playerId') else None
        result.append({'kind':kind,'date':date,'tickets':len(ts),'players':counts(player),'milestones':counts(lambda l:'|'.join(contract(l)),lambda l:l['name']+' '+str(l['threshold'])+'+ '+l['metric']),'games':counts(lambda l:l['gameId'],lambda l:l['gameLabel']),'metrics':counts(lambda l:l['metric']),'teams':counts(lambda l:l.get('team') or None),'riskConcentrationNote':'Counts describe shared outcome exposure, not independent risk or a guarantee that diversification improves expected value. Expected miss mass sums distinct-contract marginal miss probabilities; it is not a portfolio loss probability.'})
    return result

def aggregate(records):
    selected=[r for r in records if not r['archived'] and r['primary']];settled=[r for r in selected if r['allLegsGradable']];legs=[l for r in selected for l in r['legs'] if l['hit'] is not None];ps=[l['probability'] for l in legs if l['probability'] is not None]
    return {'tickets':len(selected),'settledTickets':len(settled),'wins':sum(r['outcome']=='won' for r in settled),'losses':sum(r['outcome']=='lost' for r in settled),'nearMissOne':sum(r['nearMiss']==1 for r in settled),'nearMissTwo':sum(r['nearMiss']==2 for r in settled),'hitLegs':sum(l['hit'] for l in legs),'gradedLegs':len(legs),'legHitRate':sum(l['hit'] for l in legs)/len(legs) if legs else None,'averagePredicted':sum(ps)/len(ps) if ps else None,'probabilityLegs':len(ps),'matchedProbabilityHitRate':sum(l['hit'] for l in legs if l['probability'] is not None)/len(ps) if ps else None,'distinctGameDates':len({l['date'] for r in settled for l in r['legs']}),'calendarDatesAreIndependent':False,'confirmedPaid':sum(r['confirmedPayout'] or 0 for r in selected),'confirmedProfit':sum(r['confirmedProfit'] or 0 for r in selected),'quality':dict(Counter(k for r in selected for l in r['legs'] for k,condition in [('missingPregameProbability',l['probability'] is None),('missingPregameMinutes',not l['minutes']['pregame']['available']),('ungradableLeg',l['hit'] is None),('missingActualMinutes',l['minutes']['actual'] is None)] if condition)),'calibration':calibration(selected)}

class Diagnostics:
    def __init__(self,root,path=None,sources=None):
        self.root=Path(root);self.path=Path(path or self.root/'data/postgame_diagnostics.sqlite3');self.path.parent.mkdir(parents=True,exist_ok=True);self.sources=sources or Sources(root,cache_path=self.path);self.output=self.root/'web/postgame-data';self.reports=self.root/'reports/postgame-diagnostics';self.reports.mkdir(parents=True,exist_ok=True)
        with connection(self.path) as db:
            db.execute('PRAGMA journal_mode=WAL');db.executescript('''CREATE TABLE IF NOT EXISTS pg_meta(key TEXT PRIMARY KEY,payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS pg_queue(kind TEXT,source_id TEXT,reason TEXT,PRIMARY KEY(kind,source_id));
            CREATE TABLE IF NOT EXISTS pg_latest(id TEXT PRIMARY KEY,kind TEXT,source_id TEXT,date TEXT,revision INTEGER,input_sha TEXT,payload TEXT);
            CREATE TABLE IF NOT EXISTS pg_revisions(id TEXT,revision INTEGER,at TEXT,reason TEXT,input_sha TEXT,previous_sha TEXT,payload TEXT,PRIMARY KEY(id,revision));
            CREATE TABLE IF NOT EXISTS pg_games(ticket_id TEXT,game_id TEXT,PRIMARY KEY(ticket_id,game_id));
            CREATE TABLE IF NOT EXISTS pg_box_hashes(game_id TEXT PRIMARY KEY,input_sha TEXT);
            CREATE TABLE IF NOT EXISTS pg_reports(period TEXT,revision INTEGER,sha TEXT,path TEXT,at TEXT,PRIMARY KEY(period,revision),UNIQUE(period,sha));
            CREATE TABLE IF NOT EXISTS pg_events(id INTEGER PRIMARY KEY,at TEXT,kind TEXT,payload TEXT);
            CREATE TABLE IF NOT EXISTS pg_failures(kind TEXT,source_id TEXT,at TEXT,reason TEXT,PRIMARY KEY(kind,source_id));
            CREATE TABLE IF NOT EXISTS pg_inventory(game_id TEXT,book TEXT,signature TEXT,payload TEXT,PRIMARY KEY(game_id,book));''')
    def get(self,key,default=None):
        with connection(self.path) as db:r=db.execute('SELECT payload FROM pg_meta WHERE key=?',(key,)).fetchone()
        return json.loads(r[0]) if r else default
    def put(self,key,value):
        with connection(self.path) as db:db.execute('INSERT INTO pg_meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload',(key,encode(value)))
    def enqueue(self,db,kind,key,reason):db.execute('INSERT OR REPLACE INTO pg_queue VALUES(?,?,?)',(kind,key,reason))
    def discover(self,limit=1000):
        read=0
        for kind in ('wager','pilot','exact'):
            table='bets' if kind=='wager' else 'forecasts';cursor=self.get(kind+':rows',0);rows=self.sources.read(kind,'SELECT rowid AS seq,id FROM '+table+' WHERE rowid>? ORDER BY rowid LIMIT ?',(cursor,limit))
            events='bet_events' if kind=='wager' else 'settlement_events';column='bet_id' if kind=='wager' else 'forecast_id';ec=self.get(kind+':events',0);changed=self.sources.read(kind,'SELECT id AS seq,'+column+' AS id FROM '+events+' WHERE id>? ORDER BY id LIMIT ?',(ec,limit))
            with connection(self.path) as db:
                for row in rows:self.enqueue(db,kind,row['id'],'new source ticket')
                for row in changed:self.enqueue(db,kind,row['id'],'settlement/source revision')
                for suffix,rs in [('rows',rows),('events',changed)]:
                    if rs:db.execute('INSERT INTO pg_meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload',(kind+':'+suffix,encode(rs[-1]['seq'])))
            read+=len(rows)+len(changed)
        for kind in ('pilot','exact'):
            cursor=self.get(kind+':quotes',0);entries=self.sources.read(kind,'SELECT rowid AS seq,payload FROM quotes WHERE rowid>? ORDER BY rowid LIMIT ?',(cursor,limit))
            with connection(self.path) as db:
                for entry in entries:
                    quote=json.loads(entry['payload'])
                    for gid in {l['gameId'] for l in quote.get('contracts',[])}:
                        for r in db.execute('SELECT kind,source_id FROM pg_latest JOIN pg_games ON pg_latest.id=pg_games.ticket_id WHERE game_id=?',(gid,)).fetchall():self.enqueue(db,r['kind'],r['source_id'],'archived exact-contract quote entry')
                if entries:db.execute('INSERT INTO pg_meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload',(kind+':quotes',encode(entries[-1]['seq'])))
            read+=len(entries)
        cursor=self.get('compatibility:rows',0);observations=self.sources.read('compatibility','SELECT rowid AS seq,game_id FROM observations WHERE rowid>? ORDER BY rowid LIMIT ?',(cursor,limit))
        with connection(self.path) as db:
            for observation in observations:
                for r in db.execute('SELECT kind,source_id FROM pg_latest JOIN pg_games ON pg_latest.id=pg_games.ticket_id WHERE game_id=?',(observation['game_id'],)).fetchall():self.enqueue(db,r['kind'],r['source_id'],'exact-ticket quote/compatibility observation')
            if observations:db.execute('INSERT INTO pg_meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload',('compatibility:rows',encode(observations[-1]['seq'])))
        # Cached final-box corrections also matter when a minutes change leaves
        # the binary settlement unchanged. Compare content, not fetch timestamps.
        with connection(self.path) as db:gids=[r[0] for r in db.execute('SELECT DISTINCT game_id FROM pg_games')]
        for gid in gids:
            box=self.sources.final(gid);sig=digest(meaningful(box))
            with connection(self.path) as db:
                old=db.execute('SELECT input_sha FROM pg_box_hashes WHERE game_id=?',(gid,)).fetchone()
                if old and old[0]!=sig:
                    for r in db.execute('SELECT kind,source_id FROM pg_latest JOIN pg_games ON pg_latest.id=pg_games.ticket_id WHERE game_id=?',(gid,)).fetchall():self.enqueue(db,r['kind'],r['source_id'],'cached NBA statistics corrected')
                db.execute('INSERT INTO pg_box_hashes VALUES(?,?) ON CONFLICT(game_id) DO UPDATE SET input_sha=excluded.input_sha',(gid,sig))
        return read
    def quarantine(self,q,error):
        with connection(self.path) as db:
            db.execute('INSERT OR REPLACE INTO pg_failures VALUES(?,?,?,?)',(q['kind'],q['source_id'],utc().isoformat(),type(error).__name__+': '+str(error)))
            db.execute('DELETE FROM pg_queue WHERE kind=? AND source_id=?',(q['kind'],q['source_id']))
            db.execute("INSERT INTO pg_meta VALUES('publishPending','true') ON CONFLICT(key) DO UPDATE SET payload='true'")
    def tick(self,batch=32,budget=8,should_continue=None):
        started=time.monotonic();self.sources.reset();
        if self.get('implementationSha256')!=IMPLEMENTATION_SHA:
            with connection(self.path) as db:
                for r in db.execute('SELECT kind,source_id FROM pg_latest').fetchall():self.enqueue(db,r['kind'],r['source_id'],'diagnostic implementation revision')
                db.execute('INSERT INTO pg_meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload',('implementationSha256',encode(IMPLEMENTATION_SHA)))
        discovered=self.discover();done=changed=0
        with connection(self.path) as db:queue=db.execute("SELECT * FROM pg_queue ORDER BY CASE kind WHEN 'wager' THEN 0 ELSE 1 END,source_id LIMIT ?",(batch,)).fetchall()
        for q in queue:
            if time.monotonic()-started>budget or should_continue and not should_continue():break
            try:raw=self.sources.source(q['kind'],q['source_id'])
            except (ValueError,KeyError,TypeError) as e:self.quarantine(q,e);done+=1;continue
            state=raw['settlement'].get('status',raw.get('state')) if raw else None
            if raw and state in TERMINAL:
                try:record=build_record(raw,self.sources);sig=digest(meaningful(record));key=record['id']
                except (ValueError,KeyError,TypeError) as e:self.quarantine(q,e);done+=1;continue
                with connection(self.path) as db:
                    db.execute('DELETE FROM pg_failures WHERE kind=? AND source_id=?',(q['kind'],q['source_id']));old=db.execute('SELECT * FROM pg_latest WHERE id=?',(key,)).fetchone()
                    if not old or old['input_sha']!=sig:
                        rev=old['revision']+1 if old else 1;record.update(revision=rev,inputSha256=sig);payload=encode(record)
                        db.execute('INSERT INTO pg_revisions VALUES(?,?,?,?,?,?,?)',(key,rev,utc().isoformat(),q['reason'],sig,old['input_sha'] if old else None,payload));db.execute('INSERT OR REPLACE INTO pg_latest VALUES(?,?,?,?,?,?,?)',(key,q['kind'],q['source_id'],record['date'],rev,sig,payload));db.execute('DELETE FROM pg_games WHERE ticket_id=?',(key,))
                        for gid in record['gameIds']:
                            db.execute('INSERT INTO pg_games VALUES(?,?)',(key,gid));db.execute('INSERT OR IGNORE INTO pg_box_hashes VALUES(?,?)',(gid,digest(meaningful(self.sources.final(gid)))))
                        db.execute("INSERT INTO pg_meta VALUES('publishPending','true') ON CONFLICT(key) DO UPDATE SET payload='true'");changed+=1
                    db.execute('DELETE FROM pg_queue WHERE kind=? AND source_id=?',(q['kind'],q['source_id']))
            else:
                with connection(self.path) as db:db.execute('DELETE FROM pg_queue WHERE kind=? AND source_id=?',(q['kind'],q['source_id']))
            done+=1
        if self.get('publishPending',False) or self.get('publisherVersion')!=VERSION:self.publish();self.put('publishPending',False);self.put('publisherVersion',VERSION)
        with connection(self.path) as db:
            pending=db.execute('SELECT count(*) FROM pg_queue').fetchone()[0];failures=db.execute('SELECT count(*) FROM pg_failures').fetchone()[0]
        status={'at':utc().isoformat(),'version':VERSION,'discoveredEvents':discovered,'processed':done,'revisedRecords':changed,'pending':pending,'durationSeconds':round(time.monotonic()-started,3),'status':'catching-up' if pending else 'needs-review' if failures else 'ready','sourceFailures':failures,'sourceWrites':False}
        self.put('lastRun',status);self.atomic(self.output/'worker-status.json',status);return status
    @staticmethod
    def atomic(path,value):
        path.parent.mkdir(parents=True,exist_ok=True);temp=path.with_name(path.name+'.new');temp.write_text(encode(value));temp.replace(path)
    def publish(self):
        with connection(self.path) as db:
            records=[json.loads(r[0]) for r in db.execute('SELECT payload FROM pg_latest ORDER BY date DESC,id')];history=defaultdict(list)
            for r in db.execute('SELECT id,revision,at,reason,input_sha,previous_sha FROM pg_revisions ORDER BY id,revision'):
                history[r['id']].append({k:r[k] for k in ('revision','at','reason','input_sha','previous_sha')});path=self.output/'revisions'/(r['id']+'-r'+str(r['revision'])+'.json')
                if not path.exists():
                    payload=db.execute('SELECT payload FROM pg_revisions WHERE id=? AND revision=?',(r['id'],r['revision'])).fetchone()[0];self.atomic(path,json.loads(payload))
        # Mark a canonical first primary capture; repeats remain inspectable but
        # cannot inflate overview, calibration or portfolio counts.
        seen=set()
        for r in sorted(records,key=lambda r:(r['createdAt'],r['id'])):
            key=(r['kind'],r['book'],r['family'],tuple(sorted((l['modelVersion'] or '',l.get('modelSourceHash') or '') for l in r['legs'])))
            if r['kind']!='wager' and key in seen:r['primary']=False
            if r['primary']:seen.add(key)
        summaries={kind:aggregate([r for r in records if r['kind']==kind]) for kind in ('wager','pilot','exact')};summary={'version':VERSION,'implementationSha256':IMPLEMENTATION_SHA,'generatedAt':utc().isoformat(),'kinds':summaries,'portfolio':exposure(records),'records':len(records),'note':'Actual wagers and research captures are separate. Date counts are not independent sample sizes. No causal attribution, profitability claim or model change follows from these diagnostics.'}
        index=[]
        for r in records:
            data={**r,'history':history[r['id']]};self.atomic(self.output/'tickets'/(r['id']+'.json'),data)
            index.append({k:r[k] for k in ('id','kind','sourceId','date','book','gameLabel','archived','primary','outcome','legCount','wonLegs','missedLegs','nearMiss','stake','quote','confirmedPayout','revision') }|{'highConfidenceMiss':any(l['status']=='lost' and (l['probability'] or 0)>=.9 for l in r['legs']),'names':' '.join(l['name'] for l in r['legs']),'url':'/postgame-data/tickets/'+r['id']+'.json'})
        self.atomic(self.output/'index.json',{'tickets':index});self.write_reports(records)
        with connection(self.path) as db:reports=[dict(r) for r in db.execute('SELECT period,revision,path,at FROM pg_reports ORDER BY at DESC LIMIT 100')]
        summary['reports']=reports
        with connection(self.path) as db:summary['sourceFailures']=[dict(r) for r in db.execute('SELECT * FROM pg_failures')]
        self.atomic(self.output/'summary.json',summary)
    def write_reports(self,records):
        periods=defaultdict(list)
        for r in records:
            if not r['primary'] or r['archived'] or not r['allLegsGradable']:continue
            dt=datetime.fromisoformat(r['date']);year,week,_=dt.isocalendar();periods['daily-'+r['date']].append(r);periods[f'weekly-{year}-W{week:02}'].append(r)
        for period,rs in periods.items():
            body={'version':VERSION,'period':period,'ticketRevisions':[{'id':r['id'],'revision':r['revision']} for r in sorted(rs,key=lambda r:r['id'])],'groups':{kind:aggregate([r for r in rs if r['kind']==kind]) for kind in sorted({r['kind'] for r in rs})},'nearMisses':[{'id':r['id'],'kind':r['kind'],'book':r['book'],'stake':r['stake'],'boostPercent':r['boostPercent'],'quote':r['quote'],'quotedPotentialReturn':r['quotedPotentialReturn'],'confirmedPayout':r['confirmedPayout'],'wonLegs':r['wonLegs'],'legCount':r['legCount'],'missed':r['missedLegs'],'shortfalls':[{'name':l['name'],'metric':l['metric'],'shortfall':l['shortfall'],'probability':l['probability']} for l in r['legs'] if l['status']=='lost']} for r in rs if r['nearMiss']],'portfolio':exposure(rs)};sig=digest(body)
            with connection(self.path) as db:
                if db.execute('SELECT 1 FROM pg_reports WHERE period=? AND sha=?',(period,sig)).fetchone():continue
                rev=db.execute('SELECT coalesce(max(revision),0)+1 FROM pg_reports WHERE period=?',(period,)).fetchone()[0];name=f'{period}-{VERSION}-r{rev}-{sig[:12]}.json';path=self.reports/name;self.atomic(path,body);self.atomic(self.output/'reports'/name,body)
                db.execute('INSERT INTO pg_reports VALUES(?,?,?,?,?)',(period,rev,sig,'/postgame-data/reports/'+name,utc().isoformat()))
            # Companion immutable extracts, never empty-day reports.
            for suffix,payload in [('calibration',{k:v['calibration'] for k,v in body['groups'].items()}),('data-quality',{k:v['quality'] for k,v in body['groups'].items()}),('near-misses',body['nearMisses'])]:
                if payload:self.atomic(self.reports/(name[:-5]+'-'+suffix+'.json'),{'period':period,'version':VERSION,'data':payload})
