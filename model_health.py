"""Bounded read-only forecast evaluation; additive monitoring tables, cached API.

No inference, optimizer, model promotion or wager mutation interfaces.
"""
from pathlib import Path
from datetime import datetime,timezone,timedelta,date
from collections import Counter,defaultdict
from zoneinfo import ZoneInfo
import json,hashlib,math,time,uuid,sqlite3
from model_registry import ModelRegistry,connection,encode
from model_health_metrics import POLICY,day,individual_report,joint_report,performance,block_rows
from model_drift import windows,overlap_labels
from retraining_readiness import assess
from shadow_settlement import settle
from shadow_pilot import IDS,usable
from shadow_pilot_evaluation import overlap_blocks

EVALUATOR_VERSION='model-health-v3-complete-groups'
CORE=('PTS','REB','AST','FG3M');MAX_CONTRACTS=20000;MAX_TICKETS=5000

def utc():return datetime.now(timezone.utc)
def read_db(path,sql,args=()):
    path=Path(path)
    if not path.exists():return []
    db=sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True,timeout=3);db.row_factory=sqlite3.Row
    try:return db.execute(sql,args).fetchall()
    except sqlite3.OperationalError as e:
        if 'no such table' in str(e):return []
        raise
    finally:db.close()
def key_of(value):return hashlib.sha256(encode(value).encode()).hexdigest()
def normalized(raw):
    """Reject live/late/malformed rows without changing the immutable archive."""
    s=json.loads(raw['snapshot_json']);r=s['recommendation'];at=raw['recorded_at'];tip=s['startsAt']
    if not datetime.fromisoformat(at.replace('Z','+00:00'))<datetime.fromisoformat(tip.replace('Z','+00:00')):raise ValueError('not_pregame')
    if s.get('gameStatus')!=1 or r.get('status')!='ready' or r.get('eligible') is not True or r.get('asOfDate')!=day(at):raise ValueError('not_pregame')
    p=float(r['estimatedHit'])/100
    if not math.isfinite(p) or not 0<p<1 or abs(p-float(raw['probability']))>1e-10 or s['metric'] not in CORE:raise ValueError('invalid_probability_or_stat')
    if any(str(s[k])!=str(raw[c]) for k,c in [('gameId','game_id'),('playerId','player_id'),('metric','metric'),('threshold','threshold'),('book','book')]):raise ValueError('contract_mismatch')
    policy=key_of([POLICY,raw['model_version'],s.get('modelCodeSha256')]);contract=[s['book'],s['gameId'],str(s['playerId']),s['metric'],s['threshold'],policy];group=contract[:4]+[policy]
    role=r.get('roleChanged');flags=r.get('flags',[]);team=any('team' in str(f).lower() and ('changed' in str(f).lower() or 'another team' in str(f).lower()) for f in flags) if isinstance(role,bool) else None
    n=r.get('current',{}).get('n');weight=r.get('priorWeight');leg={k:s[k] for k in ['book','gameId','playerId','metric','threshold','startsAt']};leg['id']=raw['id'];leg['playerId']=str(leg['playerId'])
    v={'id':raw['id'],'date':day(tip),'predictedAt':at,'modelVersion':raw['model_version'],'sourceSha256':s.get('modelCodeSha256'),'evaluationPolicy':policy,'book':s['book'],'metric':s['metric'],'threshold':s['threshold'],'p':p,'legs':[leg],'evidence':r.get('evidence','unknown'),'currentGamesBand':'unknown' if n is None else '0–4' if n<5 else '5–19' if n<20 else '20+','roleChanged':role,'teamChanged':team,'priorWeightBand':'unknown' if weight is None else '0–25%' if weight<25 else '25–50%' if weight<50 else '50–75%' if weight<75 else '75–100%','priorWeight':weight,'currentGames':n,'sampling':'individual grid','coverage':None}
    return key_of(contract),key_of(group),v

class HealthStore:
    def __init__(self,path):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        with connection(path) as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''CREATE TABLE IF NOT EXISTS mh_meta(key TEXT PRIMARY KEY,payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS mh_contracts(key TEXT PRIMARY KEY,group_key TEXT NOT NULL,game_id TEXT NOT NULL,day TEXT NOT NULL,p REAL NOT NULL,threshold INTEGER NOT NULL,predicted_at TEXT NOT NULL,payload TEXT NOT NULL,state TEXT NOT NULL DEFAULT 'pending',outcome INTEGER,checked_at TEXT,snapshots INTEGER NOT NULL DEFAULT 1);
            CREATE INDEX IF NOT EXISTS mh_contract_game ON mh_contracts(game_id);
            CREATE INDEX IF NOT EXISTS mh_contract_group ON mh_contracts(group_key);
            CREATE TABLE IF NOT EXISTS mh_game_checks(game_id TEXT PRIMARY KEY,source_sha TEXT,checked_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS mh_report_runs(period TEXT PRIMARY KEY,generated_at TEXT NOT NULL,path TEXT NOT NULL,sha256 TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS mh_events(id INTEGER PRIMARY KEY,at TEXT NOT NULL,kind TEXT NOT NULL,payload TEXT NOT NULL);''')
            schema=db.execute("SELECT payload FROM mh_meta WHERE key='schema'").fetchone()
            if schema and json.loads(schema[0])!=1:raise ValueError('Unsupported model health schema')
            db.execute("INSERT OR IGNORE INTO mh_meta VALUES('schema','1')")
    def get(self,key,default=None):
        with connection(self.path) as db:r=db.execute('SELECT payload FROM mh_meta WHERE key=?',(key,)).fetchone()
        return json.loads(r[0]) if r else default
    def put(self,key,value):
        with connection(self.path) as db:db.execute('INSERT INTO mh_meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload',(key,encode(value)))
    def event(self,kind,value,now=None):
        with connection(self.path) as db:db.execute('INSERT INTO mh_events(at,kind,payload) VALUES(?,?,?)',((now or utc()).isoformat(),kind,encode(value)))
    def ingest(self,batch=2000):
        cursor=self.get('cursor',0);rows=read_db(self.path,'SELECT rowid AS source_rowid,* FROM forecasts WHERE rowid>? ORDER BY rowid LIMIT ?',(cursor,batch));invalid=Counter();accepted=0
        with connection(self.path) as db:
            for raw in rows:
                try:k,g,v=normalized(raw)
                except (ValueError,KeyError,TypeError,OverflowError) as e:invalid[str(e) if isinstance(e,ValueError) else 'malformed_snapshot']+=1;continue
                l=v['legs'][0]
                old=db.execute('SELECT predicted_at,payload FROM mh_contracts WHERE key=?',(k,)).fetchone()
                if not old:db.execute('INSERT INTO mh_contracts(key,group_key,game_id,day,p,threshold,predicted_at,payload) VALUES(?,?,?,?,?,?,?,?)',(k,g,l['gameId'],v['date'],v['p'],l['threshold'],v['predictedAt'],encode(v)))
                elif (v['predictedAt'],v['id'])<(old['predicted_at'],json.loads(old['payload'])['id']):db.execute('UPDATE mh_contracts SET predicted_at=?,p=?,payload=?,snapshots=snapshots+1 WHERE key=?',(v['predictedAt'],v['p'],encode(v),k))
                else:db.execute('UPDATE mh_contracts SET snapshots=snapshots+1 WHERE key=?',(k,))
                accepted+=1
            if rows:
                previous=self.get('ingestion',{'read':0,'accepted':0,'invalid':{}});bad=Counter(previous['invalid']);bad.update(invalid)
                for k,v in [('cursor',rows[-1]['source_rowid']),('ingestion',{'read':previous['read']+len(rows),'accepted':previous['accepted']+accepted,'invalid':dict(bad)})]:db.execute('INSERT INTO mh_meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload',(k,encode(v)))
        return {'read':len(rows),'accepted':accepted,'remaining':bool(read_db(self.path,'SELECT 1 FROM forecasts WHERE rowid>? LIMIT 1',(self.get('cursor',0),)))}
    def grade(self,result_reader,now=None):
        now=now or utc();changed=0
        # Final-box readers are cache-only. Upstream fetches are deliberately
        # left to existing settlement, with one guarded missing-game fallback.
        with connection(self.path) as db:games=[r[0] for r in db.execute("SELECT game_id FROM mh_contracts WHERE checked_at IS NULL OR day>=? GROUP BY game_id ORDER BY min(coalesce(checked_at,'')),game_id LIMIT 50",((now-timedelta(days=7)).date().isoformat(),))]
        for game_id in games:
            box=result_reader(game_id)
            if not box or box.get('status')!=3:continue
            if box.get('id')!=game_id:self.event('grading_error',{'gameId':game_id,'error':'Final box identification mismatch'},now);continue
            source=key_of(box)
            with connection(self.path) as db:
                old=db.execute('SELECT source_sha FROM mh_game_checks WHERE game_id=?',(game_id,)).fetchone()
                if old and old[0]==source and not db.execute('SELECT 1 FROM mh_contracts WHERE game_id=? AND checked_at IS NULL LIMIT 1',(game_id,)).fetchone():continue
                rows=db.execute('SELECT key,payload FROM mh_contracts WHERE game_id=?',(game_id,)).fetchall()
                for r in rows:
                    v=json.loads(r['payload']);graded=settle(v['legs'],{game_id:box},now)
                    db.execute('UPDATE mh_contracts SET state=?,outcome=?,checked_at=? WHERE key=?',(graded['status'],graded['outcome'],now.isoformat(),r['key']));changed+=1
                db.execute('INSERT INTO mh_game_checks VALUES(?,?,?) ON CONFLICT(game_id) DO UPDATE SET source_sha=excluded.source_sha,checked_at=excluded.checked_at',(game_id,source,now.isoformat()))
        return changed
    def individual(self,summary_only=False,model=None):
        # Exactly one representative per model-policy/player/game/stat/book.
        # Bound complete groups, not arbitrary threshold rows. Stream every
        # threshold in the chosen groups so the nearest-80% choice is unchanged
        # when the archive passes the former 20,000-contract boundary.
        from model_health_stream import DescriptiveScores
        groups={};allrows=[];descriptive=defaultdict(DescriptiveScores);loaded=0
        with connection(self.path) as db:
            db.execute('BEGIN')
            total,total_groups=db.execute('SELECT count(*),count(DISTINCT group_key) FROM mh_contracts').fetchone()
            cursor=db.execute('''WITH selected AS (SELECT group_key,max(day) AS newest FROM mh_contracts
                GROUP BY group_key ORDER BY newest DESC,group_key LIMIT ?)
                SELECT c.* FROM mh_contracts c JOIN selected s ON s.group_key=c.group_key
                ORDER BY c.group_key,c.key''',(MAX_CONTRACTS,))
            while True:
                raw=cursor.fetchmany(500)
                if not raw:break
                for r in raw:
                    loaded+=1;v={**json.loads(r['payload']),'state':r['state'],'y':r['outcome']}
                    if not summary_only:allrows.append(v)
                    elif v['y'] in (0,1) and v['state'] in ('won','lost') and (model is None or (v['modelVersion'],v['sourceSha256'])==model):
                        descriptive[v['metric']+' '+str(v['threshold'])].add(v)
                    old=groups.get(r['group_key']);sort=(abs(v['p']-.8),v['threshold'],v['predictedAt'],v['id'])
                    if old is None or sort<old[0]:groups[r['group_key']]=(sort,v)
        selected=[v for _,v in groups.values()];scored=[r for r in selected if r['y'] in (0,1) and r['state'] in ('won','lost')]
        thresholds={k:v.report() for k,v in descriptive.items()} if summary_only else [r for r in allrows if r['y'] in (0,1) and r['state'] in ('won','lost')]
        return scored,thresholds,{'contracts':total,'loadedContracts':loaded,'totalRepresentativeGroups':total_groups,'representatives':len(selected),'settledRepresentatives':len(scored),'states':dict(Counter(r['state'] for r in selected)),'limited':total_groups>MAX_CONTRACTS,'limitUnit':'complete representative groups','snapshotIngestion':self.get('ingestion',{}),'policy':POLICY}

def joint_records(path):
    raw=read_db(path,'SELECT f.*,c.payload AS receipt FROM forecasts f LEFT JOIN pilot_commits c ON c.forecast_id=f.id WHERE f.is_primary=1 ORDER BY f.predicted_at DESC,f.id LIMIT ?',(MAX_TICKETS,));out=[]
    members=defaultdict(set)
    for row in read_db(path,'SELECT forecast_id,group_name FROM memberships WHERE forecast_id IN (SELECT id FROM forecasts WHERE is_primary=1 ORDER BY predicted_at DESC LIMIT ?)',(MAX_TICKETS,)):members[row['forecast_id']].add(row['group_name'])
    for row in raw:
        p=json.loads(row['payload'])
        # Validate later using the original durable prospective gate. Preserve
        # only fields that its gate/scorers need, not bulky histories/features.
        keep=['pilot','models','predictedAt','contextId','eligible','identity','book','slate','scanComplete','collection','settings','payout']
        v={k:p[k] for k in keep if k in p};v.update(id=row['id'],primary=True,state=row['state'],settlement=json.loads(row['settlement']),commitReceipt=json.loads(row['receipt']) if row['receipt'] else None,groups=sorted(members[row['id']]),legs=[{k:l[k] for k in ['id','gameId','playerId','startsAt','metric','threshold'] if k in l} for l in p['legs']])
        v['monitoringFeatures']={k:dict(zip(m.get('featureNames',[]),m.get('featureVector',[]))) for k,m in v.get('models',{}).items()}
        for m in v.get('models',{}).values():
            for k in ['featureVector','modelLegs','featureNames']:m.pop(k,None)
        out.append(v)
    count=read_db(path,'SELECT count(*) FROM forecasts WHERE is_primary=1');total=count[0][0] if count else 0
    return out,{'loaded':len(out),'totalPrimary':total,'limited':total>MAX_TICKETS}

class ModelHealth:
    def __init__(self,path,shadow_path,compatibility_path,bet_path,root=None,result_reader=None,result_loader=None,clock=utc):
        self.root=Path(root or Path(__file__).parent);self.store=HealthStore(path);self.registry=ModelRegistry(path,self.root);self.registry.seed();self.shadow_path=Path(shadow_path);self.compatibility_path=Path(compatibility_path);self.bet_path=Path(bet_path);self.result_reader=result_reader or self.cached_result;self.result_loader=result_loader;self.scheduler_status=None;self.clock=clock;self.next_tick=0;self.running=False;self.error=None;self.report_path=self.root/'reports/model-health';self.report_path.mkdir(parents=True,exist_ok=True)
    def cached_result(self,game_id):
        rows=read_db(self.shadow_path,'SELECT payload FROM final_games WHERE game_id=?',(game_id,));box=json.loads(rows[0][0]) if rows else None
        path=self.root/'.cache'/'nba'/('bet_result_'+game_id+'.json')
        try:disk=json.loads(path.read_text())
        except (OSError,ValueError):disk=None
        if disk and disk.get('status')==3 and (not box or disk.get('fetchedAt','')>box.get('fetchedAt','')):box=disk
        return box
    def due(self):return time.monotonic()>=self.next_tick
    def maintain(self):
        if self.running:return
        self.running=True;now=self.clock();self.error=None
        try:
            start=time.monotonic();ingest={'remaining':False}
            # Maximum 10k source rows / two seconds per idle invocation.
            for _ in range(5):
                ingest=self.store.ingest()
                if not ingest['remaining'] or time.monotonic()-start>=2:break
            self.store.grade(self.result_reader,now)
            self.fetch_missing(now)
            last=self.store.get('lastEvaluation')
            if last is None or self.store.get('evaluationVersion')!=EVALUATOR_VERSION or not ingest['remaining'] and (self.store.get('backlog',True) or (now-datetime.fromisoformat(last)).total_seconds()>=900):
                report=self.evaluate(now,complete=not ingest['remaining']);self.store.put('report',report);self.store.put('lastEvaluation',now.isoformat());self.store.put('evaluationVersion',EVALUATOR_VERSION);self.write_reports(report,now,complete=report['complete'])
            self.store.put('backlog',ingest['remaining']);self.store.put('lastSuccess',now.isoformat());self.store.put('lastError',None);self.next_tick=time.monotonic()+(0 if ingest['remaining'] else 120)
        except Exception as e:
            self.error=str(e);self.store.put('lastError',{'at':now.isoformat(),'error':str(e)});self.store.event('evaluation_failure',{'error':str(e)},now);self.next_tick=time.monotonic()+300
        finally:self.running=False
    def fetch_missing(self,now):
        if not self.result_loader:return
        rows=read_db(self.store.path,"SELECT game_id,min(json_extract(payload,'$.legs[0].startsAt')) AS tip FROM mh_contracts WHERE state='pending' GROUP BY game_id ORDER BY tip LIMIT 20")
        for r in rows:
            if self.result_reader(r['game_id']) and self.result_reader(r['game_id']).get('status')==3:continue
            if now-datetime.fromisoformat(r['tip'].replace('Z','+00:00'))<timedelta(hours=3):continue
            key='resultAttempt:'+r['game_id'];last=self.store.get(key)
            if last and (now-datetime.fromisoformat(last)).total_seconds()<3600:continue
            self.store.put(key,now.isoformat())
            try:
                box=self.result_loader(r['game_id'],False)
                if box.get('id')!=r['game_id']:raise ValueError('Result identification mismatch')
                self.store.grade(lambda gid:box if gid==r['game_id'] else None,now)
            except Exception as e:self.store.event('result_failure',{'gameId':r['game_id'],'error':str(e)},now)
            break
    def operations(self):
        result={}
        for label,query in [('lastCollection',"SELECT max(finished_at) FROM research_runs WHERE status='completed'"),('lastSettlement','SELECT max(at) FROM settlement_events'),('lastMarket',"SELECT max(checked_at) FROM research_scans WHERE status='ready'")]:
            r=read_db(self.shadow_path,query);result[label]=r[0][0] if r else None
        r=read_db(self.store.path,'SELECT max(checked_at) FROM mh_contracts');result['lastIndividualSettlement']=r[0][0] if r else None
        result['scheduler']=self.scheduler_status() if self.scheduler_status else None
        return result
    def evaluate(self,now=None,complete=True):
        from model_health_pricing import sportsbook_report
        now=now or self.clock();as_of=day(now.isoformat());registry=self.registry.records();ingestion_complete=complete
        production=next((r for r in registry if r['modelId']=='season-blend-v1' and r['status']=='production'),None)
        scored,allthresholds,quality=self.store.individual(summary_only=True,model=(production['version'],production['sourceCodeSha256'].get('recommendations.py')) if production else ('',''))
        def current(r):return production and r['modelVersion']==production['version'] and r['sourceSha256']==production['sourceCodeSha256'].get('recommendations.py')
        quality['otherModelPoliciesScored']=sum(not current(r) for r in scored);scored=[r for r in scored if current(r)]
        records,jquality=joint_records(self.shadow_path);joint,forward,graded=joint_report(records)
        individual=individual_report(scored,allthresholds);pricing=sportsbook_report(self.compatibility_path,self.bet_path,self.shadow_path,now,root=self.root,forecast_path=self.store.path,records=records)
        complete=complete and not quality['limited'] and not jquality['limited'];historical={r['modelId']:r.get('historical') for r in registry};drift={};readiness=[]
        sets={'season-blend-v1':scored}
        for k,mid in IDS.items():
            sets[mid]=[{'id':r['id'],'date':max(day(l['startsAt']) for l in r['legs']),'legs':r['legs'],'p':r['models'][k]['probability'],'y':r['settlement']['outcome'],'sampling':','.join(r['groups']),'coverage':sum(usable(r['models'][v]) for v in IDS)/4,'roleChanged':None} for r in graded if usable(r['models'][k])]
        # Standardize only archived design features with frozen training
        # centres/scales; never recompute forecasts or infer missing inputs.
        model_metadata={m['modelId']:m for m in registry}
        by_id={r['id']:r for r in graded}
        for k,mid in IDS.items():
            for item in sets[mid]:
                source=by_id[item['id']];selected=source['models']['H'].get('selectedKey') if k=='H' else k;params=model_metadata.get(IDS.get(selected),{}).get('parameters',{});names=params.get('featureNames',[]);means=params.get('mean',[]);scales=params.get('scale',[]);values=source.get('monitoringFeatures',{}).get(selected,{})
                item['features']={}
                for i,name in enumerate(names):
                    value=values.get(name)
                    if isinstance(value,(int,float)) and math.isfinite(value) and i<len(means) and i<len(scales) and scales[i]>0:
                        item['features'][(str(selected)+': ' if k=='H' else '')+name]=(value-means[i])/scales[i]
        for mid,rows in sets.items():
            drift[mid]=windows(rows,as_of,historical.get(mid));d=drift[mid]['30d'];p=performance(rows,overlap_labels(rows))
            if not complete:
                for entry in drift[mid].values():entry['status']='Insufficient evidence';entry['enoughIndependentEvidence']=False
            model=next((r for r in registry if r['modelId']==mid),None);k=next((k for k,v in IDS.items() if v==mid),None)
            sixseven={str(n):sum(len(r['legs'])==n for r in rows) for n in (6,7)} if k else None
            readiness.append(assess(mid,p,d,coverage=joint['coverage'][k]['available']/max(1,joint['coverage'][k]['denominator']) if k else 1,quote_count=pricing['validExactQuotes'],integrity=bool(model and model['integrity']['ok']),complete=complete,six_seven=sixseven,historical=historical.get(mid)))
        for model in registry:
            if model['modelId'] not in sets:
                readiness.append(assess(model['modelId'],{'n':0,'games':0,'dates':0,'players':0,'blocks':0},{'status':'Insufficient evidence'},historical=model.get('historical'),integrity=model['integrity']['ok']))
                readiness[-1]['reasons'].append('Separate research archive; no compatible frozen-pilot forward series is fabricated for this model')
        from model_health_metrics import exact_monitor
        manual_exact=exact_monitor(self.store.path.parent/'exact_shadow.sqlite3')
        from model_health_metrics import coverage_periods
        coverage_windows=coverage_periods(forward,as_of)
        statuses=[v['30d']['status'] for v in drift.values()];overall='Drift detected' if 'Drift detected' in statuses else 'Watch' if 'Watch' in statuses else 'Healthy' if statuses and all(s=='Healthy' for s in statuses) else 'Insufficient evidence'
        return {'schemaVersion':1,'evaluationVersion':EVALUATOR_VERSION,'sourceCodeSha256':{p:hashlib.sha256((self.root/p).read_bytes()).hexdigest() for p in ['model_health.py','model_health_metrics.py','model_health_stream.py','model_drift.py','retraining_readiness.py','model_health_pricing.py','model_registry.py']},'generatedAt':now.isoformat(),'asOfDate':as_of,'complete':complete,'operations':self.operations(),'overview':{'drift':overall,'individualSettled':len(scored),'jointSettled':joint['settled'],'individualDates':individual['overall']['dates'],'jointDates':joint['cohorts'][next(iter(joint['cohorts']))]['dates'],'retraining':Counter(r['recommendation'] for r in readiness)},'registry':registry,'individual':individual,'joint':joint,'manualExact':manual_exact,'jointCoverageWindows':coverage_windows,'drift':drift,'readiness':readiness,'sportsbook':pricing,'quality':{'individual':quality,'joint':jquality,'ingestionComplete':ingestion_complete,'evaluationComplete':complete},'limits':{'maxRepresentativeGroups':MAX_CONTRACTS,'maxPrimaryTickets':MAX_TICKETS,'cappedAnalysisDisablesStrongAlerts':True},'policy':{'noAutomaticRetraining':True,'noProductionReplacement':True,'historicalReferenceComparable':False,'individualPolicy':POLICY,'uncertainty':'Shared players, games and dates union two-week blocks transitively. Raw observation counts are not independent sample size.'},'limitations':['Prospective sample is selected by market availability and collection, not every NBA milestone.','Historical synthetic tickets and selected live cohorts are not exchangeable.','Missing/DNP appearances never become losses.','Model-implied EV, hypothetical pricing and manually confirmed wager outcomes are separate.','Repeated monitoring is exploratory; alerts require human investigation.','No classifier, retraining, model activation or optimizer changes.']}
    def write_reports(self,report,now,complete=True):
        if not complete:return
        local=now.astimezone(ZoneInfo('America/Toronto'));scheduled=local-timedelta(days=1) if local.hour<6 else local
        periods=['daily-'+scheduled.date().isoformat(),'weekly-'+str(scheduled.isocalendar().year)+'-W'+str(scheduled.isocalendar().week).zfill(2)]
        periods=[period+'-'+EVALUATOR_VERSION for period in periods]
        for period in periods:
            with connection(self.store.path) as db:
                if db.execute('SELECT 1 FROM mh_report_runs WHERE period=?',(period,)).fetchone():continue
            filename=period+'-'+now.strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]+'.json';path=self.report_path/filename
            payload=encode({**report,'reportPeriod':period,'reportSchedule':'First safe idle update after 06:00 America/Toronto daily; ISO-week summary at first such update each week. Missed periods are not backdated.'})
            with path.open('x') as f:f.write(payload+'\n')
            with connection(self.store.path) as db:db.execute('INSERT OR IGNORE INTO mh_report_runs VALUES(?,?,?,?)',(period,now.isoformat(),str(path.relative_to(self.root)),hashlib.sha256((payload+'\n').encode()).hexdigest()))
    def cached(self):
        report=self.store.get('report');events=read_db(self.store.path,'SELECT at,kind,payload FROM mh_events ORDER BY id DESC LIMIT 10');reports=read_db(self.store.path,'SELECT * FROM mh_report_runs ORDER BY generated_at DESC LIMIT 10')
        return {'status':'ready' if report else 'collecting','report':report,'service':{'running':self.running,'error':self.error or self.store.get('lastError'),'lastSuccess':self.store.get('lastSuccess'),'backlog':self.store.get('backlog',True),'ingestion':self.store.get('ingestion',{}),'scheduler':self.scheduler_status() if self.scheduler_status else None,'schedule':'Idle research worker; ingest up to 10,000 rows/two seconds; evaluate at most every 15 minutes, plus initial/catch-up report; daily and weekly immutable files after 06:00 ET.','events':[{**dict(e),'payload':json.loads(e['payload'])} for e in events]},'reports':[dict(r) for r in reports]}
