"""Bounded, deterministic daily summaries of saved evidence. No inference or feeds."""
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from contextlib import contextmanager
from collections import Counter
import copy, hashlib, json, math, sqlite3, time
from bet_accounting import financial_record, summarize as accounting

VERSION='daily-briefing-v1'
ET=ZoneInfo('America/Toronto')
MAX_WAGERS=2000
LINKS=[{'label':'Bet log & cash confirmations','href':'/?view=builder#bets'},
       {'label':'Ticket diagnostics','href':'/postgame-diagnostics.html#tickets'},
       {'label':'Model Health','href':'/model-health.html'},
       {'label':'Shadow validation','href':'/shadow-validation.html'},
       {'label':'Data quality','href':'/model-health.html'}]

def stamp(value):
    try:
        v=datetime.fromisoformat(str(value).replace('Z','+00:00'))
        return v if v.tzinfo is not None else None
    except (ValueError,TypeError):return None

def fresh(at,now,seconds):
    v=stamp(at)
    return v is not None and -120<=(now-v).total_seconds()<=seconds

def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def finite(v):return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)

def load(path,limit=8_000_000):
    try:
        if path.stat().st_size>limit:raise ValueError('Saved evidence exceeds size limit')
        return json.loads(path.read_text())
    except (OSError,ValueError):return None

@contextmanager
def read_db(path):
    db=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=.15)
    db.row_factory=sqlite3.Row;db.execute('PRAGMA query_only=ON');start=time.monotonic()
    db.set_progress_handler(lambda:int(time.monotonic()-start>1),1000)
    try:yield db
    finally:db.close()

def wager_date(ticket):
    times=[stamp(l.get('startsAt')) for l in ticket.get('legs',[])]
    if not times or any(v is None for v in times):return None
    # Same convention as the existing postgame date: last leg's ET slate date.
    return max(v.astimezone(ET).date().isoformat() for v in times)

def contracts(legs):return sorted((str(l.get('gameId')),str(l.get('playerId')),str(l.get('metric')),l.get('threshold')) for l in legs)

def ticket_metrics(tickets,diagnostics):
    by={r['sourceId']:r for r in diagnostics if r.get('kind')=='wager'};rows=[];missing=[]
    for t in tickets:
        r=by.get(t['id'])
        if not r or contracts(t.get('legs',[]))!=contracts(r.get('legs',[])):
            missing.append(t['id']);continue
        rows.append(r)
    fully=[r for r in rows if r.get('allLegsGradable') is True and r.get('outcome') in ('won','lost')]
    unique={};conflicts=set()
    for r in sorted(rows,key=lambda r:(r.get('createdAt',''),r.get('id',''))):
        for l in r.get('legs',[]):
            if type(l.get('hit')) is not int or l['hit'] not in (0,1):continue
            key=tuple(str(l.get(k,'')) for k in ('gameId','playerId','metric','threshold'))
            if key in unique and unique[key].get('hit')!=l['hit']:conflicts.add(key)
            if key not in unique:unique[key]=l
    legs=[l for k,l in unique.items() if k not in conflicts]
    if conflicts:
        fully=[r for r in fully if not any(tuple(str(l.get(k,'')) for k in ('gameId','playerId','metric','threshold')) in conflicts for l in r.get('legs',[]))]
    high=[]
    for l in legs:
        f=l.get('forecast') or {};at=stamp(f.get('at'));tip=stamp(l.get('startsAt'))
        if l['hit']==0 and finite(l.get('probability')) and l['probability']>=.9 and f.get('available') is True and at and tip and at<tip:
            high.append({k:l.get(k) for k in ('name','gameId','playerId','metric','threshold','probability')})
    return {'recordedWagers':len(tickets),'analyzedWagers':len(rows),'completeTickets':len(fully),
            'verifiedFinalGames':sorted({str(l['gameId']) for r in fully for l in r.get('legs',[]) if l.get('gameId')}),
            'nbaWins':sum(r['outcome']=='won' for r in fully),'nbaLosses':sum(r['outcome']=='lost' for r in fully),
            'pendingOrUngradable':len(tickets)-len(fully),'missingDiagnostics':len(missing),
            'oneLegMisses':sum(r.get('missedLegs')==1 for r in fully),'hitLegs':sum(l['hit'] for l in legs),
            'gradedDistinctLegs':len(legs),'legHitRate':sum(l['hit'] for l in legs)/len(legs) if legs else None,
            'highConfidenceMisses':high,'conflictingFinalContracts':len(conflicts),
            'note':'Distinct exact milestone events across wager references; nested targets and shared players remain dependent. NBA grading is not bookmaker cash settlement.'}

def model_summary(report,now):
    if not report or not fresh(report.get('generatedAt'),now,36*3600):
        return {'calibration':'Unavailable or stale saved evaluation','shadow':'Unavailable or stale saved comparison','drift':'Unavailable or stale saved assessment','asOf':(report or {}).get('generatedAt'),'current':False}
    overall=report.get('individual',{}).get('overall',{});registry=report.get('registry',[])
    production=next((r for r in registry if r.get('modelId')=='season-blend-v1' and r.get('status')=='production'),None)
    integrity=bool(production and production.get('integrity',{}).get('ok'))
    n=overall.get('n',0) or 0;dates=overall.get('dates',0) or 0;blocks=overall.get('blocks',0) or 0
    enough=integrity and report.get('complete') is True and n>=30 and dates>=12 and blocks>=6
    ci=overall.get('calibrationInterval') or {}
    interval=all(finite(ci.get(k)) for k in ('lower','upper')) and ci.get('lower')<=ci.get('upper')
    calibration=('Insufficient independent evidence' if not enough else 'Monitoring; no saved grouped calibration verdict')
    if enough and interval:
        calibration='Saved grouped interval flags a calibration difference' if ci['upper']<0 or ci['lower']>0 else 'No clear calibration difference in the saved grouped interval'
    cohorts=report.get('joint',{}).get('cohorts',{});supported=[]
    for name,c in cohorts.items():
        # Require an actual paired A/B/C/H comparison and its inherited floors.
        for pair in c.get('pairs',{}).values():
            interval=pair.get('brierDifference') or {}
            if pair.get('tickets',pair.get('n',0))>=30 and pair.get('blocks',0)>=6 and finite(interval.get('lower')) and finite(interval.get('upper')):supported.append(name)
    shadow='Paired evidence is available; no model is promoted' if supported else 'Not enough paired independent evidence for a model ranking'
    windows=report.get('drift',{}).get('season-blend-v1',{})
    detected=[k for k,v in windows.items() if v.get('status')=='Drift detected' and v.get('enoughIndependentEvidence') is True]
    watch=[k for k,v in windows.items() if v.get('status')=='Watch']
    ready=any(v.get('enoughIndependentEvidence') is True for v in windows.values())
    drift='Supported drift alert; review Model Health' if detected and integrity else 'Watch signal; no confirmed deterioration' if watch and integrity else 'No supported drift detected in the evaluated windows' if ready and integrity else 'Insufficient evidence to assess drift'
    return {'calibration':calibration if integrity else 'Model integrity needs verification','shadow':shadow,'drift':drift,
            'representativeForecasts':n,'gameDates':dates,'overlapBlocks':blocks,'predictedHit':overall.get('predicted'),'observedHit':overall.get('observed'),
            'shadowSettled':report.get('joint',{}).get('settled',0),'pairedCohorts':sorted(set(supported)),
            'productionIdentity':{'modelId':production.get('modelId'),'version':production.get('version'),'sourceCodeSha256':production.get('sourceCodeSha256')} if production else None,
            'asOf':report.get('generatedAt'),'current':True,'integrityVerified':integrity,'detectedWindows':detected,
            'note':'Saved prospective monitoring, not a new evaluation. No model fitting, strategy comparison or automatic promotion.'}

def operational_summary(quality,now):
    current=bool(quality and fresh(quality.get('generatedAt'),now,180))
    checks=(quality or {}).get('checks',[]) if current else []
    groups={'markets':('market.',),'freshness':('nba.schedule','market.'),'collection':('research.scheduler','research.archive'),
            'settlement':('settlement.',),'backups':('storage.backup','storage.offhost')}
    rank={'healthy':0,'unknown':1,'degraded':2,'incomplete':3,'unavailable':4}
    states={}
    for key,prefixes in groups.items():
        rs=[c for c in checks if any(str(c.get('stage','')).startswith(p) for p in prefixes)]
        status=max((c.get('status','unknown') for c in rs),key=lambda x:rank.get(x,1)) if rs else 'unknown'
        if key=='backups' and not {'local-backup','offhost-backup'}<={r.get('id') for r in rs} and status=='healthy':status='unknown'
        states[key]={'status':status,'checks':[{'id':c.get('id'),'status':c.get('status'),'message':c.get('message'),'sourceAt':c.get('sourceAt'),'verifiedAt':c.get('verifiedAt')} for c in rs]}
    confirmed=[{'stage':c.get('stage'),'code':i.get('code'),'message':i.get('message')} for c in checks for i in c.get('issues',[]) if i.get('confirmed') is True]
    confirmed += [{'stage':c.get('stage'),'code':c.get('id'),'message':c.get('message')} for c in checks if c.get('confirmed') is True and c.get('status')!='healthy']
    return {'current':current,'asOf':(quality or {}).get('generatedAt'),'groups':states,'confirmedProblems':confirmed,
            'note':'Unknown coverage is not healthy. Market withdrawal or missing coverage alone is not proof of a software defect.'}

def settle_gate(day,schedule,final_ids,tickets,metrics,now):
    if now.astimezone(ET).date()<=date.fromisoformat(day):return {'ready':False,'state':'waiting','reason':'The slate date has not ended.'}
    if now.astimezone(ET).hour<6:return {'ready':False,'state':'waiting','reason':'Waiting for the 6 a.m. ET postgame window.'}
    known=bool(schedule and schedule.get('date')==day and isinstance(schedule.get('games'),list))
    games=schedule['games'] if known else []
    # Postgame diagnostics only grade legs backed by saved final-game evidence.
    # This includes verified journal final results absent from the shared cache.
    final_ids=final_ids|set(metrics.get('verifiedFinalGames',[]))
    unresolved=[g.get('id') for g in games if g.get('status')!=3 and g.get('id') not in final_ids]
    recorded_ids={l.get('gameId') for t in tickets for l in t.get('legs',[])}
    unknown_wager_games=recorded_ids-final_ids-{g.get('id') for g in games if g.get('status')==3}
    if known and not unresolved and not unknown_wager_games and not metrics['missingDiagnostics'] and not metrics.get('conflictingFinalContracts'):
        return {'ready':True,'state':'ready','scope':'Verified cached NBA slate','scheduledGames':len(games),'unverifiedGames':0}
    if recorded_ids and not unknown_wager_games and not metrics['missingDiagnostics'] and not metrics.get('conflictingFinalContracts'):
        return {'ready':True,'state':'partial','scope':'Recorded wager games verified; full slate unverified','scheduledGames':len(games) if known else None,
                'unverifiedGames':len(set(unresolved)),'reason':'Recorded wager games have saved final results. The full NBA slate is not completely verified; other game data remains partial.'}
    if now.astimezone(ET).hour>=12:
        return {'ready':True,'state':'partial','scope':'Partial saved evidence','scheduledGames':len(games) if known else None,
                'unverifiedGames':len(set(unresolved)|unknown_wager_games),'reason':'Some schedule/final/diagnostic evidence is unavailable. Results remain partial; missing data is not a loss.'}
    return {'ready':False,'state':'waiting','reason':'Waiting for saved final-game and diagnostic evidence. No new provider request is made.','unverifiedGames':len(set(unresolved)|unknown_wager_games)}

def make_brief(day,tickets,diagnostics,report,quality,research,now,gate):
    metrics=ticket_metrics(tickets,diagnostics);cash=accounting(tickets,now=now)
    if not tickets:cash.update(complete=True,grossReturnedCents=0,netCents=0,roi=None)
    models=model_summary(report,now);ops=operational_summary(quality,now)
    notes=[]
    for r in (research or {}).get('items',[]):
        published=stamp(r.get('publishedAt'))
        if published and published<=now and (now-published).total_seconds()<=7*86400 and r.get('productionImpact') is False:
            notes.append({k:r.get(k) for k in ('id','title','summary','publishedAt','source','sourceSha256','href','productionImpact')})
    return {'version':VERSION,'slateDate':day,'state':gate['state'],'readTimeSeconds':30,'gate':gate,
            'financial':cash,'tickets':metrics,'models':models,'operations':ops,'research':notes[:2],
            'productionAction':'Monitoring only. This briefing does not change probabilities, optimization, recommendations or stakes.',
            'sources':{'journal':'bets.sqlite3: preserved actual wagers','diagnostics':'postgame_diagnostics.sqlite3:pg_latest','modelHealthAt':(report or {}).get('generatedAt'),'dataQualityAt':(quality or {}).get('generatedAt'),'cashBasis':'User-reported sportsbook cash confirmation; NBA grades and potential returns are separate.'},
            'links':LINKS,'limitations':['Research tickets and archived wagers excluded.','A near miss or high-confidence miss does not identify a cause or a model defect.','One slate and overlapping milestone outcomes do not establish calibration or profitability.']}

class DailyBriefing:
    def __init__(self,root,clock=lambda:datetime.now(timezone.utc)):
        self.root=Path(root);self.clock=clock;self.output=self.root/'web/daily-briefing-data'
    @staticmethod
    def atomic(path,value):
        path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix(path.suffix+'.new');tmp.write_text(json.dumps(value,sort_keys=True,allow_nan=False));tmp.replace(path)
    def recover(self):
        # The existing derived database is already included in every consistent
        # backup. New namespaced pg_meta keys require no schema migration.
        with read_db(self.root/'data/postgame_diagnostics.sqlite3') as db:
            row=db.execute("SELECT payload FROM pg_meta WHERE key='daily-briefing:index'").fetchone()
            if not row:return load(self.output/'index.json',2_000_000) or {'version':VERSION,'days':[]}
            index=json.loads(row[0]);restored=0
            for item in index['days']:
                for entry in [item,*item.get('history',[])]:
                    name=Path(entry['url']).name
                    if not name.startswith(item['date']+'-r') or Path(name).suffix!='.json':raise ValueError('Invalid archived briefing path')
                    dest=self.output/'history'/name
                    if dest.exists():continue
                    if restored>=64:break
                    r=db.execute('SELECT payload FROM pg_meta WHERE key=?',(entry['archiveKey'],)).fetchone()
                    if r:self.atomic(dest,json.loads(r[0]));restored+=1
        saved=load(self.output/'index.json')
        if saved!=index:self.atomic(self.output/'index.json',index)
        return index
    def archive(self,brief,index,key):
        db=sqlite3.connect(self.root/'data/postgame_diagnostics.sqlite3',timeout=.15)
        try:
            with db:
                raw=json.dumps(brief,sort_keys=True,allow_nan=False)
                old=db.execute('SELECT payload FROM pg_meta WHERE key=?',(key,)).fetchone()
                if old and old[0]!=raw:raise ValueError('Immutable briefing archive conflict')
                db.execute('INSERT OR IGNORE INTO pg_meta VALUES(?,?)',(key,raw))
                db.execute("INSERT INTO pg_meta VALUES('daily-briefing:index',?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload",(json.dumps(index,sort_keys=True),))
        finally:db.close()
    def sources(self):
        with read_db(self.root/'data/bets.sqlite3') as db:
            rs=db.execute('SELECT id,created_at,archived,payload,settlement FROM bets ORDER BY created_at DESC,id LIMIT ?',(MAX_WAGERS+1,)).fetchall()
        if len(rs)>MAX_WAGERS:raise ValueError('Journal exceeds bounded briefing cohort; no truncated financial totals published')
        tickets=[{'id':r['id'],'createdAt':r['created_at'],'archived':bool(r['archived']),**json.loads(r['payload']),'settlement':json.loads(r['settlement'])} for r in rs]
        tickets=[t for t in tickets if not t.get('archived') and financial_record(t)['scope']=='wager']
        try:
            with read_db(self.root/'data/forecasts.sqlite3') as db:
                r=db.execute("SELECT payload FROM mh_meta WHERE key='report'").fetchone();report=json.loads(r[0]) if r else None
        except (sqlite3.Error,ValueError):report=None
        return tickets,report
    def run(self,should_continue=lambda:True):
        now=self.clock();day=(now.astimezone(ET).date()-timedelta(days=1)).isoformat()
        try:
            index=self.recover()
            tickets,report=self.sources();today=[t for t in tickets if wager_date(t)==day]
            if any(wager_date(t) is None for t in tickets):raise ValueError('A wager lacks a verified slate date; no incomplete daily totals are inferred')
            with read_db(self.root/'data/postgame_diagnostics.sqlite3') as db:
                records=[json.loads(r[0]) for r in db.execute("SELECT payload FROM pg_latest WHERE kind='wager' AND date=? LIMIT ?",(day,MAX_WAGERS+1))]
            final_ids=set()
            for name in ('shadow_forecasts.sqlite3','exact_shadow.sqlite3'):
                try:
                    with read_db(self.root/'data'/name) as db:final_ids.update(r[0] for r in db.execute('SELECT game_id FROM final_games LIMIT 4000'))
                except sqlite3.Error:pass
            schedule=load(self.root/'.cache/nba'/('schedule_'+day+'.json'))
            gate=settle_gate(day,schedule,final_ids,today,ticket_metrics(today,records),now)
            if not should_continue():return {'status':'deferred','reason':'Yielded to existing scheduled work'}
            if not gate['ready']:
                value={'status':'waiting','targetDate':day,'reason':gate['reason'],'checkedAt':now.isoformat()}
                previous=load(self.output/'status.json') or {}
                if {k:v for k,v in previous.items() if k!='checkedAt'}!={k:v for k,v in value.items() if k!='checkedAt'} or not fresh(previous.get('checkedAt'),now,900):self.atomic(self.output/'status.json',value)
                return value
            brief=make_brief(day,today,records,report,load(self.root/'.cache/data-quality/status.json'),load(self.root/'docs/daily-briefing-research.json'),now,gate)
            # Observation clocks remain in the evidence. They do not force a new
            # daily revision when the conclusions/counts are unchanged.
            def stable(v):
                if isinstance(v,dict):return {k:stable(x) for k,x in v.items() if k not in ('asOf','sourceAt','verifiedAt','modelHealthAt','dataQualityAt')}
                if isinstance(v,list):return [stable(x) for x in v]
                return v
            sig=digest(stable(brief));old=next((r for r in index['days'] if r['date']==day),None)
            if old and old['sha256']==sig:return {'status':'unchanged','date':day,'revision':old['revision']}
            rev=old['revision']+1 if old else 1;brief.update(revision=rev,generatedAt=now.isoformat(),sha256=sig,previousSha256=old['sha256'] if old else None)
            name=day+'-r'+str(rev)+'-'+sig[:12]+'.json';path=self.output/'history'/name
            if path.exists():raise ValueError('Immutable briefing revision already exists')
            key='daily-briefing:'+day+':r'+str(rev)
            item={'date':day,'revision':rev,'sha256':sig,'generatedAt':brief['generatedAt'],'url':'/daily-briefing-data/history/'+name,'state':brief['state'],'archiveKey':key,'history':([*old.get('history',[]),{k:v for k,v in old.items() if k!='history'}] if old else [])}
            index['days']=[r for r in index['days'] if r['date']!=day]+[item];index['days'].sort(key=lambda r:r['date'],reverse=True)
            index.update(version=VERSION,latest=index['days'][0]['url'],updatedAt=now.isoformat());self.archive(brief,index,key)
            self.atomic(path,brief);self.atomic(self.root/'reports/daily-briefing/history'/name,brief);self.atomic(self.output/'index.json',index)
            self.atomic(self.output/'status.json',{'status':brief['state'],'targetDate':day,'revision':rev,'checkedAt':now.isoformat()})
            return {'status':'published','date':day,'revision':rev,'path':str(path),'wagerAndForecastSourcesReadOnly':True,'derivedArchiveWritten':True}
        except (sqlite3.Error,OSError,ValueError,KeyError,TypeError) as e:
            value={'status':'unavailable','targetDate':day,'reason':'Saved briefing evidence is unavailable; no financial or performance conclusion is inferred.','exceptionType':type(e).__name__,'checkedAt':now.isoformat()}
            self.atomic(self.output/'status.json',value);return value
