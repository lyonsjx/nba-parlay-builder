"""Versioned user-confirmed promotions; isolated from wagers and forecasts."""
from pathlib import Path
from datetime import datetime,timezone
from contextlib import contextmanager
import copy,hashlib,json,math,re,sqlite3,uuid
from betlog import instant
CORE=('PTS','REB','AST','FG3M')
def utc():return datetime.now(timezone.utc)
def encode(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(v):return hashlib.sha256(encode(v).encode()).hexdigest()
def effective(p,now):
    p=copy.deepcopy(p)
    if p['status']=='available':
        if p.get('expiresAt') and instant(p['expiresAt'])<=now:p['status']='expired'
        elif p.get('remainingUses')==0:p['status']='used'
    return p

def promotion(data,now):
    fields={'id','version','book','label','boostPercent','maxStake','bonusCap','minOdds','maxOdds','minLegs','maxLegs','markets','dates','expiresAt','maxUses','remainingUses','status','stake','returnGoal','minHit','legCounts','confirmed'}
    if not isinstance(data,dict) or set(data)-fields:raise ValueError('Unknown promotion field')
    p=copy.deepcopy(data);p.setdefault('id',str(uuid.uuid4()));p.setdefault('version',0)
    if not re.fullmatch(r'[0-9a-f-]{36}',str(p['id'])) or type(p['version']) is not int or p['version']<0:raise ValueError('Invalid promotion identity/version')
    if p.get('book') not in ('fanduel','bet365'):raise ValueError('Choose a sportsbook')
    p.setdefault('label','');p.setdefault('status','unknown')
    if not isinstance(p['label'],str) or not 1<=len(p['label'].strip())<=100:raise ValueError('Name this promotion')
    p['label']=p['label'].strip()
    if p['status'] not in ('available','used','expired','disabled','unknown'):raise ValueError('Invalid promotion status')
    for k,v in [('stake',25),('returnGoal',200),('minHit',80),('legCounts',[6,7]),('bonusCap',None),('maxOdds',None)]:p.setdefault(k,v)
    for k,lo,hi in [('boostPercent',.01,10000),('maxStake',.01,10000),('bonusCap',0,1e7),('minOdds',1.000001,100001),('maxOdds',1.000001,100001),('stake',.01,10000),('returnGoal',.01,1e7),('minHit',0,100)]:
        v=p.get(k)
        if v is None:continue
        if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError('Invalid '+k)
    for k in ('minLegs','maxLegs','maxUses','remainingUses'):
        v=p.get(k)
        if v is not None and (type(v) is not int or not (0 if k=='remainingUses' else 1)<=v<=(8 if k.endswith('Legs') else 1000)):raise ValueError('Invalid '+k)
    if p.get('minLegs') and p.get('maxLegs') and p['minLegs']>p['maxLegs']:raise ValueError('Invalid leg-count range')
    if p.get('maxUses') is not None and p.get('remainingUses') is not None and p['remainingUses']>p['maxUses']:raise ValueError('Remaining uses exceed maximum uses')
    if p.get('maxOdds') and p.get('minOdds') and p['maxOdds']<p['minOdds']:raise ValueError('Maximum odds below minimum odds')
    if p.get('maxStake') and p['stake']>p['maxStake']:raise ValueError('Stake exceeds promotion maximum; explicitly choose a smaller stake')
    if p['returnGoal']<=p['stake']:raise ValueError('Target total return must exceed the stake')
    counts=p['legCounts']
    if not isinstance(counts,list) or not counts or len(counts)>8 or len(set(counts))!=len(counts) or any(type(n) is not int or not 1<=n<=8 for n in counts):raise ValueError('Choose exact leg counts from 1 to 8')
    p['legCounts']=sorted(counts)
    if p.get('markets') is not None and (not isinstance(p['markets'],list) or not p['markets'] or len(set(p['markets']))!=len(p['markets']) or any(v not in CORE for v in p['markets'])):raise ValueError('Supported eligible markets: PTS, REB, AST, FG3M')
    if p.get('dates') is not None:
        if not isinstance(p['dates'],list) or not 1<=len(p['dates'])<=31:raise ValueError('Specify eligible game dates')
        for d in p['dates']:
            if not isinstance(d,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',d):raise ValueError('Invalid eligible date')
            datetime.strptime(d,'%Y-%m-%d')
        p['dates']=sorted(set(p['dates']))
    if p.get('expiresAt'):
        exp=instant(p['expiresAt'])
        if exp.tzinfo is None:raise ValueError('Expiration must include a time zone')
        p['expiresAt']=exp.isoformat()
    required=('boostPercent','maxStake','minOdds','minLegs','maxLegs','markets','dates','expiresAt','maxUses','remainingUses')
    missing=[k for k in required if p.get(k) in (None,'',[])]
    if p['status']=='available' and (missing or p.get('confirmed') is not True):raise ValueError('Confirm availability and all required promotion terms: '+', '.join(missing))
    if p['status']=='available' and not any(p['minLegs']<=n<=p['maxLegs'] for n in counts):raise ValueError('No selected exact leg count qualifies for this promotion')
    p['confirmed']=p.get('confirmed') is True
    return effective(p,now)

class BoostStore:
    def __init__(self,path,clock=utc):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True);self.clock=clock
        with self.connect() as db:
            v=db.execute('PRAGMA user_version').fetchone()[0]
            if v not in (0,1):raise RuntimeError('Unsupported boost schema')
            db.executescript('''PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS promotions(id TEXT PRIMARY KEY,version INTEGER NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS promotion_history(id TEXT NOT NULL,version INTEGER NOT NULL,at TEXT NOT NULL,action TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(id,version));
CREATE TABLE IF NOT EXISTS evaluations(id TEXT PRIMARY KEY,promotion_id TEXT NOT NULL,version INTEGER NOT NULL,at TEXT NOT NULL,input_hash TEXT NOT NULL,payload TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS boost_evaluation_lookup ON evaluations(promotion_id,at);
CREATE TABLE IF NOT EXISTS quotes(id TEXT PRIMARY KEY,evaluation_id TEXT NOT NULL,at TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS boost_actions(request_id TEXT PRIMARY KEY,promotion_id TEXT NOT NULL,action TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS market_snapshots(key TEXT PRIMARY KEY,payload TEXT NOT NULL);
PRAGMA user_version=1;''')
    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path,timeout=2);db.execute('PRAGMA busy_timeout=2000')
        try:
            with db:yield db
        finally:db.close()
    def list(self):
        with self.connect() as db:return [effective(json.loads(r[0]),self.clock()) for r in db.execute('SELECT payload FROM promotions ORDER BY id')]
    def get(self,id):
        with self.connect() as db:r=db.execute('SELECT payload FROM promotions WHERE id=?',(id,)).fetchone()
        if not r:raise KeyError('Promotion not found')
        return effective(json.loads(r[0]),self.clock())
    def save(self,data,action='configured'):
        p=promotion(data,self.clock())
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE');old=db.execute('SELECT version FROM promotions WHERE id=?',(p['id'],)).fetchone()
            if (old[0] if old else 0)!=p['version']:raise ValueError('Promotion changed; reopen settings')
            if not old and db.execute('SELECT count(*) FROM promotions').fetchone()[0]>=100:raise ValueError('Promotion archive limit reached')
            if p['status']=='available' and db.execute('SELECT count(*) FROM promotions WHERE id!=? AND json_extract(payload,"$.status")="available"',(p['id'],)).fetchone()[0]>=8:raise ValueError('At most eight active promotions')
            p['version']+=1;raw=encode(p)
            db.execute('INSERT OR REPLACE INTO promotions VALUES(?,?,?)',(p['id'],p['version'],raw))
            db.execute('INSERT INTO promotion_history VALUES(?,?,?,?,?)',(p['id'],p['version'],self.clock().isoformat(),action,raw))
        return p
    def use(self,id,version,request_id):
        request_id=str(uuid.UUID(request_id))
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE');old=db.execute('SELECT promotion_id,payload FROM boost_actions WHERE request_id=?',(request_id,)).fetchone()
            if old:
                if old[0]!=id:raise ValueError('Usage confirmation belongs to another promotion')
                return json.loads(old[1])
            r=db.execute('SELECT payload FROM promotions WHERE id=?',(id,)).fetchone()
            if not r:raise KeyError('Promotion not found')
            p=effective(json.loads(r[0]),self.clock())
            if p['version']!=version:raise ValueError('Promotion changed; review current terms')
            if p['status']!='available' or p['remainingUses']<=0:raise ValueError('Promotion is not available')
            p['remainingUses']-=1;p['version']+=1;p=effective(p,self.clock());raw=encode(p)
            db.execute('UPDATE promotions SET version=?,payload=? WHERE id=?',(p['version'],raw,id))
            db.execute('INSERT INTO promotion_history VALUES(?,?,?,?,?)',(id,p['version'],self.clock().isoformat(),'explicitly-used',raw))
            db.execute('INSERT INTO boost_actions VALUES(?,?,?,?)',(request_id,id,'explicitly-used',raw))
        return p
    def expire(self):
        with self.connect() as db:rows=[json.loads(r[0]) for r in db.execute('SELECT payload FROM promotions')]
        for p in rows:
            if p['status']!=effective(p,self.clock())['status']:
                try:self.save({**p,'status':effective(p,self.clock())['status']},'expired-or-exhausted')
                except ValueError:pass
    def latest(self,id):
        with self.connect() as db:r=db.execute('SELECT payload FROM evaluations WHERE promotion_id=? ORDER BY rowid DESC LIMIT 1',(id,)).fetchone()
        return json.loads(r[0]) if r else None
    def evaluation(self,id):
        with self.connect() as db:r=db.execute('SELECT payload FROM evaluations WHERE id=?',(id,)).fetchone()
        if not r:raise KeyError('Evaluation not found')
        return json.loads(r[0])
    def record(self,p,input_hash,result):
        r={**result,'id':str(uuid.uuid4()),'promotionId':p['id'],'promotionVersion':p['version'],'book':p['book'],'evaluatedAt':self.clock().isoformat(),'inputHash':input_hash}
        with self.connect() as db:db.execute('INSERT INTO evaluations VALUES(?,?,?,?,?,?)',(r['id'],p['id'],p['version'],r['evaluatedAt'],input_hash,encode(r)))
        return r
    def quote(self,evaluation_id,value):
        q={**value,'id':str(uuid.uuid4()),'evaluationId':evaluation_id}
        with self.connect() as db:db.execute('INSERT INTO quotes VALUES(?,?,?,?)',(q['id'],evaluation_id,self.clock().isoformat(),encode(q)))
        return q
    def quotes(self,evaluation_id):
        with self.connect() as db:return [json.loads(r[0]) for r in db.execute('SELECT payload FROM quotes WHERE evaluation_id=? ORDER BY rowid DESC',(evaluation_id,))]
    def boards(self,day,book):
        with self.connect() as db:return [json.loads(r[0]) for r in db.execute('SELECT payload FROM market_snapshots WHERE key LIKE ?',(day+'|'+book+'|%',))]
    def board(self,day,book,gid,metric,b):
        with self.connect() as db:db.execute('INSERT OR REPLACE INTO market_snapshots VALUES(?,?)',('|'.join((day,book,gid,metric)),encode(b)))
