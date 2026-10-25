"""Append-only manual SGP observations; separate from wagers and forecasts."""
from pathlib import Path
from datetime import datetime,timezone,timedelta
import copy,json,sqlite3,uuid,math
from contextlib import contextmanager
from points import decimal_odds
from betlog import instant
from sgp_validation import contract

def encode(v):return json.dumps(v,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def ticket_id(legs):return encode(sorted(encode([encode(list(contract(l)[:4])),l['threshold']]) for l in legs))
def utc():return datetime.now(timezone.utc)
class CompatibilityStore:
    def __init__(self,path,clock=utc):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True);self.clock=clock
        with self.connect() as db:
            version=db.execute('PRAGMA user_version').fetchone()[0]
            if version not in (0,1):raise RuntimeError('Unsupported compatibility database schema')
            db.executescript('CREATE TABLE IF NOT EXISTS observations(id TEXT PRIMARY KEY,request_id TEXT UNIQUE NOT NULL,book TEXT NOT NULL,game_id TEXT NOT NULL,ticket_id TEXT NOT NULL,observed_at TEXT NOT NULL,recorded_at TEXT NOT NULL,payload TEXT NOT NULL); CREATE INDEX IF NOT EXISTS compatibility_lookup ON observations(book,game_id,observed_at); PRAGMA user_version=1;')
    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path,timeout=10)
        try:
            with db:yield db
        finally:db.close()
    def list(self,book,game_id):
        with self.connect() as db:return [json.loads(r[0]) for r in db.execute('SELECT payload FROM observations WHERE book=? AND game_id=? ORDER BY observed_at DESC,id LIMIT 1000',(book,game_id))]
    def record(self,data,legs,settings):
        allowed={'jobId','ticketId','requestId','scope','indices','status','observedAt','notes','american','baseAmerican','addedIndex','allLegsAccepted','pairExplicit','supersedes','sameTerms'}
        if not isinstance(data,dict) or set(data)-allowed:raise ValueError('Unknown compatibility feedback field')
        request_id=str(uuid.UUID(str(data.get('requestId'))))
        scope=data.get('scope','ticket');status=data.get('status')
        if scope not in ('ticket','pair') or status not in ('accepted','rejected','redundant','unknown'):raise ValueError('Choose an observation outcome and exact-ticket or explicit-pair scope')
        indices=data.get('indices',list(range(len(legs)))) if scope=='pair' else list(range(len(legs)))
        if not isinstance(indices,list) or len(set(indices))!=len(indices) or any(type(i) is not int or not 0<=i<len(legs) for i in indices):raise ValueError('Invalid observed selections')
        if scope=='pair' and (len(indices)!=2 or data.get('pairExplicit') is not True):raise ValueError('An explicit pair restriction requires exactly two selections and your confirmation')
        if len(indices)<2:raise ValueError('Record at least two SGP selections')
        selected=[copy.deepcopy(legs[i]) for i in indices]
        if len({l['book'] for l in selected})!=1 or len({l['gameId'] for l in selected})!=1:raise ValueError('Compatibility feedback must identify one sportsbook and game')
        selected=[{k:l[k] for k in ('id','book','gameId','playerId','name','metric','threshold','american','decimal','startsAt','checkedAt','updatedAt','gameStatus','priceStale','offerUnavailable','team','teamId','identityStatus','identityVersion','identityMethod','sourceProvider','sourceFixtureId','sourceMarketId','sourceSelectionId') if k in l} for l in selected]
        now=self.clock();observed=instant(data.get('observedAt'))
        if observed.tzinfo is None or not now-timedelta(days=30)<=observed<=now+timedelta(seconds=120):raise ValueError('Choose a timestamp within the last 30 days, not in the future')
        notes=data.get('notes','')
        if not isinstance(notes,str) or len(notes)>1000:raise ValueError('Notes must be at most 1,000 characters')
        all_accepted=data.get('allLegsAccepted',status=='accepted')
        if type(all_accepted) is not bool or status=='accepted' and not all_accepted or status not in ('accepted','redundant') and all_accepted:raise ValueError('Confirm whether all listed legs were included')
        terms={k:settings[k] for k in ('stake','boost','funding','bonusStakeReturned')}
        def quote(value,ls):
            if value in (None,''):return None
            if isinstance(value,bool):raise ValueError('Enter valid pre-boost American odds')
            decimal_odds(value)
            if abs(float(value))>10000000:raise ValueError('Quote exceeds supported American odds')
            return {'book':ls[0]['book'],'ticketId':ticket_id(ls),'legs':ls,'american':int(float(value)),'observedAt':observed.isoformat(),'sourceType':'user-observation','allLegsAccepted':all_accepted,'terms':terms}
        added=data.get('addedIndex')
        if added is not None and (type(added) is not int or added not in indices):raise ValueError('Choose the added selection from this observation')
        if status=='redundant' and added is None:raise ValueError('Identify the selection that did not increase payout')
        base=[l for i,l in zip(indices,selected) if i!=added]
        if data.get('baseAmerican') not in (None,'') and added is None:raise ValueError('Identify the added leg before entering the smaller ticket’s quote')
        full_quote=quote(data.get('american'),selected);base_quote=quote(data.get('baseAmerican'),base) if added is not None else None
        # A rejected additional selection is not part of the new quoted ticket.
        # The smaller ticket may nevertheless have been accepted.
        if base_quote:
            base_quote['allLegsAccepted']=True
            base_quote['termsConfirmed']=data.get('sameTerms') is True
        record={'id':str(uuid.uuid4()),'requestId':request_id,'book':selected[0]['book'],'gameId':selected[0]['gameId'],'ticketId':ticket_id(selected),'scope':scope,'pairExplicit':scope=='pair','status':status,'legs':selected,'sourceType':'user-observation','source':'Manual sportsbook observation entered in Courtside','observedAt':observed.isoformat(),'recordedAt':now.isoformat(),'notes':notes,'quote':full_quote,'baseQuote':base_quote,'addedKey':encode([encode(list(contract(legs[added])[:4])),legs[added]['threshold']]) if added is not None else None,'terms':terms,'supersedes':data.get('supersedes')}
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if record['supersedes']:
                old=db.execute('SELECT payload FROM observations WHERE id=?',(record['supersedes'],)).fetchone()
                if not old or any(json.loads(old[0])[k]!=record[k] for k in ('book','gameId','ticketId','scope')):raise ValueError('A correction must refer to the same recorded ticket and scope')
            old=db.execute('SELECT payload FROM observations WHERE request_id=?',(request_id,)).fetchone()
            if old:
                previous=json.loads(old[0]);comparison={k:v for k,v in record.items() if k not in ('id','recordedAt')}
                if comparison!={k:v for k,v in previous.items() if k not in ('id','recordedAt')}:raise ValueError('This feedback request was already used for a different observation')
                return previous
            db.execute('INSERT INTO observations VALUES(?,?,?,?,?,?,?,?)',(record['id'],request_id,record['book'],record['gameId'],record['ticketId'],record['observedAt'],record['recordedAt'],encode(record)))
        return record
    def patterns(self):
        with self.connect() as db:rows=[json.loads(r[0]) for r in db.execute('SELECT payload FROM observations ORDER BY observed_at DESC LIMIT 10000')]
        groups={}
        for r in rows:
            same=len({l['playerId'] for l in r['legs']})==1
            key=(r['book'],r['scope'],r['status'],same,tuple(sorted(l['metric'] for l in r['legs'])))
            g=groups.setdefault(key,{'book':r['book'],'scope':r['scope'],'status':r['status'],'samePlayer':same,'metrics':key[-1],'observations':0,'games':set(),'tickets':set(),'latestAt':r['observedAt']})
            g['observations']+=1;g['games'].add(r['gameId']);g['tickets'].add(r['ticketId'])
        return [{**g,'games':len(g['games']),'tickets':len(g['tickets']),'inferredRule':False,'note':'Descriptive recurrence only; no generalized restriction is applied.'} for g in groups.values()]
