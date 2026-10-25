"""Auditable provider coverage, independent of model eligibility and forecasts.

Unknown is the default: a successful response is never supplier completeness.
Only a verified expected-count/page contract can certify a response as complete.
"""
from pathlib import Path
from datetime import datetime,timezone
from contextlib import contextmanager
import copy,gzip,hashlib,json,sqlite3,time
import math
from email.utils import parsedate_to_datetime
from points import canonical_name,milestone_allowed,quote_is_fresh
VERSION='market-coverage-v1'
ROOT=Path(__file__).resolve().parent
CORE=('PTS','REB','AST','FG3M')
def encode(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(v):return hashlib.sha256(encode(v).encode()).hexdigest()
def epoch(v):
    try:return datetime.fromisoformat(str(v).replace('Z','+00:00')).timestamp()
    except (ValueError,TypeError):return 0

def retry_delay(response,default=60,now=None):
    """Honor numeric and HTTP-date Retry-After without shortening provider waits."""
    now=time.time() if now is None else now
    try:
        value=response.headers.get('Retry-After')
        try:delay=float(value)
        except (TypeError,ValueError):delay=parsedate_to_datetime(value).timestamp()-now
        return max(default,delay) if math.isfinite(delay) else default
    except (AttributeError,TypeError,ValueError,OverflowError):return default

def provider_state(metadata,received):
    m=metadata or {};reasons=[]
    if any(m.get(k) for k in ('has_more','hasMore','next_cursor','nextCursor','next','next_page','truncated','warming')):reasons.append('Provider indicates additional, truncated or warming data; completeness is unverified')
    if m.get('failedPages') or m.get('failedRequests'):reasons.append('A provider page/request failed')
    # Only an explicit, verified adapter contract is accepted; catalog-wide
    # match_count/market_count are NOT per-player expected counts.
    e=m.get('verifiedCompletenessEvidence')
    verified=isinstance(e,dict) and e.get('scope')=='requested-market' and type(e.get('expectedContracts')) is int and e['expectedContracts']==received and type(e.get('pages')) is int and e['pages']>0 and e.get('loadedPages')==e['pages']
    if isinstance(e,dict) and not verified:reasons.append('Expected count/page evidence does not match the received response')
    return ('partial' if reasons else 'complete' if verified else 'unknown'),reasons

def source_coverage(provider,book,game,metric,event,raw,parsed,checked,metadata=None):
    status,reasons=provider_state(metadata,len(raw));names=lambda rows:sorted({r.get('name','') for r in rows if r.get('name')})
    # raw is an exact full-game native X+ family, before target/price validation.
    valid=[r for r in raw if r.get('validPrice') and r.get('validIdentity') and milestone_allowed(metric,r.get('threshold'),book)]
    original=[{**r,'name':r.get('sportsbookName') or r['name']} for r in parsed]
    result={'version':VERSION,'provider':provider,'book':book,'gameId':game['id'],'eventId':str(event),'metric':metric,'sourceAt':checked,'sourceEpoch':epoch(checked),'sourceHash':digest(raw),'status':status,'providerCompletenessVerified':status=='complete','scope':'Exact full-game native X+ family; other periods and exotic/over-under contracts are outside this market browser','reasons':reasons,'counts':{'rawPlayers':len(names(raw)),'validMilestonePlayers':len(names(valid)),'parsedPlayers':len(names(original)),'rawContracts':len(raw),'parsedContracts':len(parsed),'suspendedContracts':sum(bool(r.get('offerUnavailable')) for r in parsed),'unpricedOrInvalidContracts':sum(not r.get('validPrice') or not r.get('validIdentity') for r in raw),'outsideConfiguredMilestones':sum(not milestone_allowed(metric,r.get('threshold'),book) for r in raw)},'sourcePlayerNames':names(raw),'parsedPlayerNames':names(original),'raw':raw}
    if not raw:result.update(status='unavailable',reasons=reasons+['No native full-game X+ records received; absence is not confirmed empty'])
    if set(names(valid))-set(names(original)):result.update(status='partial',reasons=reasons+['Valid-looking native player records were not retained; inspect duplicate/contract diagnostics'])
    return result

def board_coverage(source,rows,game,now=None):
    c=copy.deepcopy(source or {'version':VERSION,'provider':'unrecorded','status':'unknown','providerCompletenessVerified':False,'reasons':['This saved snapshot predates provider coverage metadata'],'counts':{},'sourceAt':None,'sourceHash':None});c.pop('raw',None)
    now=now or datetime.now(timezone.utc);people=lambda rs:{str(r.get('playerId') or canonical_name(r.get('sportsbookName') or r.get('name'))) for r in rs}
    def current(r):
        starts=epoch(r.get('startsAt') or game.get('startsAt'));stamp=epoch(r.get('checkedAt') or r.get('updatedAt'));live=r.get('gameStatus',game.get('status'))==2 or 0<starts<=now.timestamp()
        phase_stamp=epoch(r.get('checkedAt') if r.get('book')=='bet365' or r.get('sourceProvider')=='fanlinewire' else r.get('updatedAt'))
        return r.get('gameStatus',game.get('status'))!=3 and starts>0 and not r.get('offerUnavailable') and not r.get('priceStale') and -120<=now.timestamp()-stamp<=(120 if live else 900) and (not live or starts<=phase_stamp<=now.timestamp()+120)
    available=[r for r in rows if current(r)]
    resolved=[r for r in rows if r.get('playerId')];unmatched=[r for r in rows if not r.get('playerId')]
    c['counts'].update(cachedPlayers=len(people(rows)),resolvedPlayers=len(people(resolved)),unmatchedPlayers=len(people(unmatched)),availablePlayers=len(people(available)),recommendationEligiblePlayers=len(people([r for r in rows if r.get('recommendation',{}).get('eligible')])))
    c['teams']={team:{'players':len(people([r for r in rows if (r.get('team') or r.get('feedTeam'))==team])),'availablePlayers':len(people([r for r in available if (r.get('team') or r.get('feedTeam'))==team])),'names':sorted({r['name'] for r in rows if (r.get('team') or r.get('feedTeam'))==team})} for team in (game['away']['abbreviation'],game['home']['abbreviation'])}
    c['game']={k:game.get(k) for k in ('id','startsAt','status','away','home')}
    c['players']=[{'key':str(r.get('playerId') or canonical_name(r.get('sportsbookName') or r['name'])),'name':r['name'],'team':r.get('team') or r.get('feedTeam') or '', 'verified':bool(r.get('playerId')),'available':any(str(v.get('playerId') or canonical_name(v.get('sportsbookName') or v['name']))==str(r.get('playerId') or canonical_name(r.get('sportsbookName') or r['name'])) for v in available)} for r in {str(v.get('playerId') or canonical_name(v.get('sportsbookName') or v['name'])):v for v in rows}.values()]
    c['unmatchedNames']=sorted({r.get('sportsbookName') or r['name'] for r in unmatched});c['missingFromParsed']=sorted(set(c.get('sourcePlayerNames',[]))-set(c.get('parsedPlayerNames',[])))
    if rows and not available:c.update(status='unavailable',reasons=c['reasons']+['Only stale/suspended saved references remain; no currently verified offered price'])
    if any(r.get('priceStale') for r in rows) and available:c.update(status='partial',reasons=c['reasons']+['Some current-market prices are unconfirmed'])
    return c

class CoverageStore:
    def __init__(self,path=None):
        self.path=Path(path or ROOT/'data/market_coverage.sqlite3');self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:db.executescript('''PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS snapshots(id TEXT PRIMARY KEY,book TEXT NOT NULL,game_id TEXT NOT NULL,metric TEXT NOT NULL,source_epoch REAL NOT NULL,recorded_at REAL NOT NULL,profile TEXT NOT NULL,raw_gzip BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS latest(book TEXT NOT NULL,game_id TEXT NOT NULL,metric TEXT NOT NULL,snapshot_id TEXT NOT NULL,PRIMARY KEY(book,game_id,metric));
CREATE TABLE IF NOT EXISTS anomalies(id TEXT PRIMARY KEY,book TEXT NOT NULL,game_id TEXT NOT NULL,metric TEXT NOT NULL,at REAL NOT NULL,previous_id TEXT,current_id TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS retries(book TEXT NOT NULL,game_id TEXT NOT NULL,metric TEXT NOT NULL,at REAL NOT NULL,PRIMARY KEY(book,game_id,metric));
CREATE TABLE IF NOT EXISTS retry_results(id INTEGER PRIMARY KEY,anomaly_id TEXT NOT NULL,at REAL NOT NULL,payload TEXT NOT NULL);
PRAGMA user_version=1;''')
    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path,timeout=2);db.execute('PRAGMA busy_timeout=2000')
        try:
            with db:yield db
        finally:db.close()
    def observe(self,source,rows,game,now=None):
        now=now or datetime.now(timezone.utc);profile=board_coverage(source,rows,game,now);raw=copy.deepcopy((source or {}).get('raw',[]));key=(rows[0].get('book') if rows else (source or {}).get('book'),game['id'],(source or {}).get('metric'));stamp=(source or {}).get('sourceEpoch',0)
        identity=[(r.get('sportsbookName') or r['name'],r.get('playerId'),r.get('team'),r.get('threshold'),r.get('offerUnavailable')) for r in rows];id=digest([key,profile.get('sourceHash'),stamp,identity,profile['counts']['availablePlayers'],profile['status']])
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE');old=db.execute('SELECT s.id,s.profile,s.source_epoch FROM latest l JOIN snapshots s ON s.id=l.snapshot_id WHERE l.book=? AND l.game_id=? AND l.metric=?',key).fetchone()
            previous=json.loads(old[1]) if old else None;reasons=[]
            if previous and old[0]!=id:
                a=previous['counts'].get('cachedPlayers',0);b=profile['counts']['cachedPlayers']
                if a>=4 and b<a and b<=a*.5:reasons.append('Player count fell by at least 50%')
                before_available=previous['counts'].get('availablePlayers',0);after_available=profile['counts']['availablePlayers']
                if before_available>=4 and after_available<before_available and after_available<=before_available*.5:reasons.append('Currently available player count fell by at least 50%')
                for team,before in previous.get('teams',{}).items():
                    after=profile['teams'].get(team,{}).get('players',0)
                    if before['players']>=4 and after<before['players'] and after<=before['players']*.5:reasons.append(team+' player count fell by at least 50%')
                if a and not b:reasons.append('Previously supplied category disappeared')
                if profile['counts']['unmatchedPlayers']>previous['counts'].get('unmatchedPlayers',0):reasons.append('Identity-resolution failures increased')
                if stamp<old[2]:reasons.append('Out-of-order provider snapshot; latest pointer preserved')
            if profile['status']=='partial':reasons.extend(profile.get('reasons',[]))
            db.execute('INSERT OR IGNORE INTO snapshots VALUES(?,?,?,?,?,?,?,?)',(id,*key,stamp,time.time(),encode(profile),gzip.compress(encode(raw).encode())))
            if not old or stamp>=old[2]:db.execute('INSERT OR REPLACE INTO latest VALUES(?,?,?,?)',(*key,id))
            anomaly=None
            if reasons:
                aid=digest([old[0] if old else None,id,sorted(set(reasons))]);dropped=sorted(set((previous or {}).get('parsedPlayerNames',[]))-set(profile.get('parsedPlayerNames',[])))
                # Derived offerUnavailable also covers stale/fallback/phase
                # guards. Only raw provider flags prove an explicit suspension.
                explicit=bool(raw) and all(r.get('active') is False for r in raw)
                anomaly={'id':aid,'book':key[0],'gameId':key[1],'metric':key[2],'previousSnapshotId':old[0] if old else None,'snapshotId':id,'reasons':sorted(set(reasons)),'droppedNames':dropped,'withdrawalStatus':'Explicitly suspended in raw provider entries; permanent withdrawal is unverified' if explicit else 'Unknown; availability, age or game-phase changes do not prove intentional withdrawal','investigationTrigger':True,'offersRestoredFromHistory':False}
                db.execute('INSERT OR IGNORE INTO anomalies VALUES(?,?,?,?,?,?,?,?)',(aid,*key,time.time(),old[0] if old else None,id,encode(anomaly)))
        return profile,anomaly
    def claim_retry(self,book,gid,metric,now=None):
        now=time.time() if now is None else now
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE');old=db.execute('SELECT at FROM retries WHERE book=? AND game_id=? AND metric=?',(book,gid,metric)).fetchone()
            if old and now-old[0]<300:return False
            db.execute('INSERT OR REPLACE INTO retries VALUES(?,?,?,?)',(book,gid,metric,now));return True
    def retry_result(self,id,result):
        with self.connect() as db:db.execute('INSERT INTO retry_results(anomaly_id,at,payload) VALUES(?,?,?)',(id,time.time(),encode(result)))

def stored_profiles(path,book,gid):
    path=Path(path)
    if not path.exists():return {}
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=2) as db:
        return {m:json.loads(raw) for m,raw in db.execute('SELECT l.metric,s.profile FROM latest l JOIN snapshots s ON s.id=l.snapshot_id WHERE l.book=? AND l.game_id=?',(book,gid))}
