"""Read-only pricing research and append-only context for manual quote observations.

No sportsbook requests, wager mutations, forecast changes or optimization hooks.
"""
from pathlib import Path
from datetime import datetime,timezone
from contextlib import closing
import hashlib,json,math,re,sqlite3,subprocess,threading,uuid
from sgp_feedback import ticket_id
ROOT=Path(__file__).resolve().parent
LOCK=threading.RLock();MAX_ROWS=10000

def utc():return datetime.now(timezone.utc)
def encode(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)
def read_rows(path,table,columns='*',limit=MAX_ROWS):
    path=Path(path)
    if not path.is_file():return [],False
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=3)) as db:
            db.row_factory=sqlite3.Row
            if not db.execute('SELECT 1 FROM sqlite_master WHERE type="table" AND name=?',(table,)).fetchone():return [],False
            rows=db.execute(f'SELECT {columns} FROM {table} ORDER BY rowid DESC LIMIT ?',(limit+1,)).fetchall()
            return [dict(r) for r in rows[:limit]],len(rows)>limit
    except sqlite3.Error:
        raise RuntimeError('Saved pricing source temporarily unavailable') from None

def context_path(compat):return Path(compat).with_name('sgp_pricing_context.sqlite3')
def capture_context(store,record,ticket,observed_now=False):
    """Store only new metadata separately; original quote payload stays unchanged."""
    selected={(l['book'],l['gameId'],str(l['playerId']),l['metric'],l['threshold']) for l in record['legs']}
    legs=[l for l in ticket['legs'] if (l['book'],l['gameId'],str(l['playerId']),l['metric'],l['threshold']) in selected]
    ps=[l.get('recommendation',{}).get('estimatedHit') for l in legs]
    probability=math.prod(p/100 for p in ps) if observed_now and len(ps)==len(selected) and all(isinstance(p,(float,int)) and not isinstance(p,bool) and math.isfinite(p) and 0<=p<=100 for p in ps) else None
    value={'observationId':record['id'],'book':record['book'],'gameId':record['gameId'],'ticketId':record['ticketId'],
      'observedAt':record['observedAt'],'capturedAt':record['recordedAt'],'probability':probability,
      'probabilityBasis':'server-generated Bayesian marginal product available before this checked-now quote; independence, not calibrated SGP probability' if observed_now else 'Current generated probabilities withheld: availability before the historical observation cannot be established',
      'compatibilityAtGeneration':ticket.get('compatibility',{}).get('status'),'source':'authoritative generated-ticket snapshot'}
    path=context_path(store.path)
    with closing(sqlite3.connect(path,timeout=10)) as db:
        with db:
            version=db.execute('PRAGMA user_version').fetchone()[0]
            if version not in (0,1):raise ValueError('Unsupported pricing context schema')
            db.executescript('CREATE TABLE IF NOT EXISTS quote_context(observation_id TEXT PRIMARY KEY,payload TEXT NOT NULL); PRAGMA user_version=1;')
            old=db.execute('SELECT payload FROM quote_context WHERE observation_id=?',(record['id'],)).fetchone()
            if old and old[0]!=encode(value):raise ValueError('An existing quote context is immutable')
            db.execute('INSERT OR IGNORE INTO quote_context VALUES(?,?)',(record['id'],encode(value)))
    return value

def safe_context(store,record,ticket,observed_now=False):
    try:capture_context(store,record,ticket,observed_now=observed_now);return None
    except (ValueError,sqlite3.Error,OSError):return 'Quote saved; research context unavailable. The exact observation is preserved.'

def quick_quote(data,store,service,clock=utc):
    allowed={'jobId','ticketId','requestId','american','allLegsAccepted','supersedes'}
    if not isinstance(data,dict) or set(data)-allowed or data.get('allLegsAccepted') is not True:raise ValueError('Confirm the displayed pre-boost quote includes every listed selection')
    value=str(data.get('american','')).strip().replace(',','')
    if not re.fullmatch(r'[+-]?\d{3,8}',value) or not 100<=abs(int(value))<=10000000:raise ValueError('Enter whole pre-boost American odds, such as +775 or -150')
    request=str(uuid.UUID(str(data.get('requestId'))));ticket,terms=service.generated(data.get('jobId'),data.get('ticketId'))
    # Serialize the default observation time with the idempotency lookup. A lost
    # response followed by Retry must reuse the first timestamp and observation.
    with LOCK:
        with store.connect() as db:old=db.execute('SELECT payload FROM observations WHERE request_id=?',(request,)).fetchone()
        observed=json.loads(old[0])['observedAt'] if old else clock().isoformat()
        record=store.record({'jobId':data.get('jobId'),'ticketId':data.get('ticketId'),'requestId':request,'status':'accepted','scope':'ticket',
           'american':value,'allLegsAccepted':True,'observedAt':observed,'supersedes':data.get('supersedes')},ticket['legs'],terms)
        warning=safe_context(store,record,ticket,observed_now=True)
    return {'observation':record,'evidence':store.list(record['book'],record['gameId']),'researchWarning':warning}

FORECAST_COLUMNS="id,json_extract(payload,'$.book') AS book,json_extract(payload,'$.predictedAt') AS predicted_at,json_extract(payload,'$.legs') AS legs,json_extract(payload,'$.payout.actualQuote') AS quote"
def compact_forecast(r):
    legs=json.loads(r['legs'] or '[]');keys=('book','gameId','playerId','name','metric','threshold','american','decimal','checkedAt','priceStale','offerUnavailable','startsAt','gameStatus')
    return {'sourceId':r['id'],'book':r['book'],'predictedAt':r['predicted_at'],
       'legs':[{**{k:l[k] for k in keys if k in l},'recommendation':{'estimatedHit':l.get('recommendation',{}).get('estimatedHit')}} for l in legs],
       'payout':{'actualQuote':json.loads(r['quote']) if r['quote'] else None}}

def archived_contexts(dataset,path,limit=200):
    """Join only existing pre-observation marginal forecasts; never recompute."""
    path=Path(path)
    if not path.exists():return [],False
    candidates=[]
    for e in dataset.get('compatibility',[]):
        for q in (e.get('quote'),e.get('baseQuote')):
            if q:candidates.append((q.get('book'),q.get('legs',[]),q.get('observedAt')))
    for q in dataset.get('shadowQuotes',[]):candidates.append((q.get('book'),q.get('contracts',[]),q.get('receivedAt')))
    for b in dataset.get('bets',[]):
        q=b.get('quoteObservation')
        if q and not b.get('archived'):candidates.append((b.get('book'),b.get('legs',[]),q.get('observedAt')))
    seen=set();out=[];processed=0
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=3)) as db:
        db.row_factory=sqlite3.Row
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='forecasts'").fetchone():return [],False
        for book,legs,observed in candidates:
            if not observed or not legs:continue
            try:at=datetime.fromisoformat(observed.replace('Z','+00:00'));identity=ticket_id(legs)
            except (ValueError,KeyError,TypeError):continue
            if at.tzinfo is None:continue
            key=(book,identity,observed)
            if key in seen:continue
            seen.add(key);processed+=1
            if processed>limit:return out,True
            rows=[]
            for l in legs:
                found=db.execute('SELECT id,recorded_at,probability,model_version FROM forecasts WHERE book=? AND game_id=? AND player_id=? AND metric=? AND threshold=? AND julianday(recorded_at)<=julianday(?) ORDER BY julianday(recorded_at) DESC LIMIT 1',
                 (book,l.get('gameId'),str(l.get('playerId')),l.get('metric'),l.get('threshold'),at.isoformat())).fetchone()
                if not found:break
                try:age=(at-datetime.fromisoformat(found['recorded_at'].replace('Z','+00:00'))).total_seconds()
                except (ValueError,TypeError):break
                p=found['probability']
                if not 0<=age<=900 or not isinstance(p,(int,float)) or not math.isfinite(p) or not 0<=p<=1:break
                rows.append(found)
            if len(rows)!=len(legs) or len({r['model_version'] for r in rows})!=1:continue
            out.append({'book':book,'ticketId':identity,'observedAt':observed,'probability':math.prod(r['probability'] for r in rows),
              'forecastIds':[r['id'] for r in rows],'modelVersion':rows[0]['model_version'],'predictedThrough':max(r['recorded_at'] for r in rows),
              'probabilityBasis':'Matching archived pregame Bayesian marginals within 15 minutes before quote; independence product, not a live/joint probability'})
    return out,False

def collect(compat,bet,shadow,exact=None,forecast_limit=MAX_ROWS):
    observations,cap=read_rows(compat,'observations','payload');contexts,cc=read_rows(context_path(compat),'quote_context','payload')
    bets,bc=read_rows(bet,'bets','id,created_at,archived,payload')
    quotes,qc=read_rows(shadow,'quotes','id,payload');forecasts,fc=read_rows(shadow,'forecasts',FORECAST_COLUMNS,limit=forecast_limit)
    extra,ec=read_rows(exact,'forecasts',FORECAST_COLUMNS,limit=forecast_limit) if exact else ([],False)
    cleanbets=[]
    for row in bets:
        d=json.loads(row['payload']);keys=('book','legs','quotedAmerican','quoteObservation','priceSource','baseDecimal','stake','boostPercent','funding','bonusStakeReturned')
        cleanbets.append({**{k:d[k] for k in keys if k in d},'id':row['id'],'createdAt':row['created_at'],'archived':bool(row['archived'])})
    dataset={'capturedAt':utc().isoformat(),'compatibility':[json.loads(r['payload']) for r in observations],
      'contexts':[json.loads(r['payload']) for r in contexts],'bets':cleanbets,'shadowQuotes':[{'id':r['id'],**json.loads(r['payload'])} for r in quotes],
      'forecasts':[compact_forecast(r) for r in forecasts+extra],
      'limits':{'maximumPerTable':MAX_ROWS,'maximumForecastsPerSource':forecast_limit,'truncated':any((cap,cc,bc,qc,fc,ec))},'privacy':'Notes and wager settlement payloads are excluded; all source databases are read-only.'}
    try:dataset['marginalContexts'],truncated=archived_contexts(dataset,Path(compat).parent/'forecasts.sqlite3')
    except sqlite3.Error:raise RuntimeError('Archived pricing context temporarily unavailable') from None
    dataset['limits']['probabilityContextsTruncated']=truncated
    return dataset

def report(dataset,root=ROOT):
    node=__import__('shutil').which('node')
    if not node:raise RuntimeError('Node is required for the existing quote/contract validators')
    raw=encode(dataset)
    if len(raw.encode())>64*1024*1024:raise ValueError('Pricing research input exceeded supported size')
    try:proc=subprocess.run([node,str(Path(root)/'sgp_pricing_intelligence.mjs')],input=raw,text=True,capture_output=True,timeout=30)
    except subprocess.TimeoutExpired:raise RuntimeError('Pricing analysis timed out; source observations are preserved') from None
    if proc.returncode:raise RuntimeError('Pricing analysis unavailable; source observations are preserved')
    return json.loads(proc.stdout)
