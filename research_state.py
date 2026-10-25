"""Durable automated-research configuration, fenced lease, runs and scan history."""
from datetime import datetime,timezone,timedelta
from pathlib import Path
import copy,json,math,shutil,uuid
from betlog import instant
from shadow_models import digest

DEFAULTS={'windowsMinutes':[240,120,30],'windowGraceMinutes':20,'scheduleSeconds':300,'tickSeconds':30,
 'dailyArchiveLimit':240,'marketWorkers':2,'marketTimeoutSeconds':180,'maxAttempts':3,'retryBaseSeconds':60,
 'minimumLeadSeconds':90,'researchSampleLimit':2,'diversityLimit':2,'ticketsPerSize':8,'seed':'automated-shadow-v1',
 'books':['fanduel','bet365'],'ticketSizes':[6,7],'stake':25,'returnGoal':200,'minHit':70,'minDecimal':1.2,
 'boost':0,'poolLimit':80,'beamWidth':160,'nodePath':shutil.which('node') or ''}
POLICY='automated-pregame-windows-v1'


def utc():return datetime.now(timezone.utc)
def config(value=None):
    c=copy.deepcopy(DEFAULTS)
    if value:
        if set(value)-set(c):raise ValueError('Unknown research configuration field')
        c.update(value)
    bounds={'windowGraceMinutes':(1,60),'scheduleSeconds':(60,3600),'tickSeconds':(10,300),'dailyArchiveLimit':(1,5000),
      'marketWorkers':(1,2),'marketTimeoutSeconds':(15,600),'maxAttempts':(1,4),'retryBaseSeconds':(30,1800),
      'minimumLeadSeconds':(60,600),'researchSampleLimit':(0,12),'diversityLimit':(0,4),'ticketsPerSize':(3,20),
      'poolLimit':(8,240),'beamWidth':(4,1000)}
    for k,(lo,hi) in bounds.items():
        v=c[k]
        if type(v) is not int or not lo<=v<=hi:raise ValueError('Invalid research '+k)
    for k,lo,hi in [('stake',.01,10000),('returnGoal',.01,1e7),('minHit',0,100),('minDecimal',1,100),('boost',0,10000)]:
        if isinstance(c[k],bool) or not isinstance(c[k],(int,float)) or not math.isfinite(c[k]) or not lo<=c[k]<=hi:raise ValueError('Invalid research '+k)
    if c['returnGoal']<=c['stake']:raise ValueError('Return goal must exceed stake')
    if not isinstance(c['windowsMinutes'],list) or not c['windowsMinutes'] or len(c['windowsMinutes'])>6 or any(type(v) is not int or not 5<=v<=1440 for v in c['windowsMinutes']):raise ValueError('Invalid research windows')
    c['windowsMinutes']=sorted(set(c['windowsMinutes']),reverse=True)
    if c['books']!=['fanduel','bet365']:raise ValueError('Automated research scans both configured sportsbooks')
    if not isinstance(c['ticketSizes'],list) or not c['ticketSizes'] or any(type(v) is not int or not 1<=v<=8 for v in c['ticketSizes']):raise ValueError('Invalid research ticket sizes')
    c['ticketSizes']=sorted(set(c['ticketSizes']))
    if not isinstance(c['seed'],str) or not 1<=len(c['seed'])<=100:raise ValueError('Invalid research seed')
    if not isinstance(c['nodePath'],str) or not Path(c['nodePath']).is_absolute() or not Path(c['nodePath']).is_file():raise ValueError('Configure an absolute installed Node.js executable')
    return c


class ResearchState:
    def __init__(self,store):
        self.store=store
        with store.connect() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS research_configs(id TEXT PRIMARY KEY,created_at TEXT NOT NULL,payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS research_control(id INTEGER PRIMARY KEY CHECK(id=1),config_id TEXT NOT NULL,enabled INTEGER NOT NULL,verified_at TEXT);
            CREATE TABLE IF NOT EXISTS research_lease(name TEXT PRIMARY KEY,owner TEXT NOT NULL,expires_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS research_runs(id TEXT PRIMARY KEY,slate TEXT NOT NULL,book TEXT NOT NULL,config_id TEXT NOT NULL,
              status TEXT NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,next_retry TEXT,created_at TEXT NOT NULL,started_at TEXT,finished_at TEXT,
              owner TEXT,request TEXT NOT NULL,result TEXT NOT NULL DEFAULT '{}');
            CREATE TABLE IF NOT EXISTS research_scans(run_id TEXT NOT NULL,game_id TEXT NOT NULL,book TEXT NOT NULL,metric TEXT NOT NULL,
              checked_at TEXT NOT NULL,status TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(run_id,game_id,book,metric));
            CREATE TABLE IF NOT EXISTS research_attempts(run_id TEXT NOT NULL,attempt INTEGER NOT NULL,finished_at TEXT NOT NULL,status TEXT NOT NULL,
              payload TEXT NOT NULL,PRIMARY KEY(run_id,attempt));
            CREATE TABLE IF NOT EXISTS research_events(id INTEGER PRIMARY KEY,at TEXT NOT NULL,kind TEXT NOT NULL,payload TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS research_scan_time ON research_scans(checked_at,status);
            CREATE INDEX IF NOT EXISTS forecast_collection_origin ON forecasts(json_extract(payload,'$.collection.origin'),slate);
            ''')
            initial=config();key=digest(initial);now=utc().isoformat()
            db.execute('INSERT OR IGNORE INTO research_configs VALUES(?,?,?)',(key,now,json.dumps(initial)))
            db.execute('INSERT OR IGNORE INTO research_control VALUES(1,?,0,NULL)',(key,))
    def settings(self):
        with self.store.connect() as db:r=db.execute('SELECT c.*,s.enabled,s.verified_at FROM research_configs c JOIN research_control s ON s.config_id=c.id WHERE s.id=1').fetchone()
        return {'version':r['id'],'enabled':bool(r['enabled']),'verifiedAt':r['verified_at'],'config':json.loads(r['payload'])}
    def configure(self,values=None,enabled=None,verified=False):
        old=self.settings();c=config({**old['config'],**(values or {})});key=digest(c)
        if enabled is not None and type(enabled) is not bool:raise ValueError('Enabled must be true or false')
        now=utc().isoformat();allow=old['verifiedAt'] if old['version']==key else None
        if verified:allow=now
        target=old['enabled'] if enabled is None else enabled
        if target and not allow:raise ValueError('Run startup checks before enabling this research configuration')
        with self.store.connect() as db:
            db.execute('INSERT OR IGNORE INTO research_configs VALUES(?,?,?)',(key,now,json.dumps(c)))
            db.execute('UPDATE research_control SET config_id=?,enabled=?,verified_at=? WHERE id=1',(key,int(target),allow))
        self.event('configuration',{'version':key,'enabled':target});return self.settings()
    def event(self,kind,payload):
        with self.store.connect() as db:db.execute('INSERT INTO research_events(at,kind,payload) VALUES(?,?,?)',(utc().isoformat(),kind,json.dumps(payload)))
    def lease(self,owner,seconds=120,now=None):
        now=(now or utc()).timestamp()
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("INSERT INTO research_lease VALUES('scheduler',?,?) ON CONFLICT(name) DO UPDATE SET owner=excluded.owner,expires_at=excluded.expires_at WHERE research_lease.expires_at<? OR research_lease.owner=?",(owner,now+seconds,now,owner))
            r=db.execute("SELECT owner FROM research_lease WHERE name='scheduler'").fetchone()
            return r['owner']==owner
    def owns(self,owner):
        with self.store.connect() as db:r=db.execute("SELECT * FROM research_lease WHERE name='scheduler'").fetchone()
        return bool(r and r['owner']==owner and r['expires_at']>utc().timestamp())
    def release(self,owner):
        with self.store.connect() as db:db.execute('DELETE FROM research_lease WHERE owner=?',(owner,))
    def enqueue(self,request,cfg,manual=False,now=None):
        now=now or utc();key=digest({**{k:v for k,v in request.items() if k!='initialStatus'},'configVersion':cfg['version'],**({'nonce':str(uuid.uuid4())} if manual else {})})
        with self.store.connect() as db:db.execute('INSERT OR IGNORE INTO research_runs(id,slate,book,config_id,status,created_at,request) VALUES(?,?,?,?,?,?,?)',
            (key,request['slate'],request['book'],cfg['version'],request.get('initialStatus','planned'),now.isoformat(),json.dumps(request)))
        return key
    def run(self,key):
        with self.store.connect() as db:r=db.execute('SELECT * FROM research_runs WHERE id=?',(key,)).fetchone()
        return {**dict(r),'request':json.loads(r['request']),'result':json.loads(r['result'])} if r else None
    def claim(self,key,owner,now=None):
        if not self.owns(owner):return False
        now=now or utc()
        with self.store.connect() as db:
            cursor=db.execute("UPDATE research_runs SET status='running',attempts=attempts+1,started_at=?,owner=? WHERE id=? AND status IN ('planned','retry') AND (next_retry IS NULL OR next_retry<=?)",(now.isoformat(),owner,key,now.isoformat()))
            return bool(cursor.rowcount)
    def finish(self,key,owner,status,result,next_retry=None):
        if not self.owns(owner):raise RuntimeError('Research lease lost; no execution acknowledgement')
        with self.store.connect() as db:
            now=utc().isoformat();row=db.execute('SELECT attempts FROM research_runs WHERE id=? AND owner=?',(key,owner)).fetchone()
            if not row:raise RuntimeError('Execution owner changed')
            db.execute('INSERT OR IGNORE INTO research_attempts VALUES(?,?,?,?,?)',(key,row['attempts'],now,status,json.dumps(result)))
            db.execute('UPDATE research_runs SET status=?,finished_at=?,result=?,next_retry=? WHERE id=? AND owner=?',
                (status,now,json.dumps(result),next_retry,key,owner))
    def recover(self,owner,now=None):
        if not self.owns(owner):return
        with self.store.connect() as db:db.execute("UPDATE research_runs SET status='retry',next_retry=?,result=? WHERE status='running' AND owner<>?",((now or utc()).isoformat(),json.dumps({'warning':'Recovered interrupted run; all pregame conditions will be rechecked'}),owner))
    def scans(self,key,values,owner=None):
        with self.store.connect() as db:
            if owner:
                db.execute('BEGIN IMMEDIATE')
                lease=db.execute("SELECT owner,expires_at FROM research_lease WHERE name='scheduler'").fetchone()
                if not lease or lease['owner']!=owner or lease['expires_at']<=utc().timestamp():raise RuntimeError('Research lease lost before scan persistence')
            for v in values:db.execute('INSERT OR REPLACE INTO research_scans VALUES(?,?,?,?,?,?,?)',(key,v['gameId'],v['book'],v['metric'],v['checkedAt'],v['status'],json.dumps(v)))
    def history(self,limit=30):
        with self.store.connect() as db:return [dict(r)|{'request':json.loads(r['request']),'result':json.loads(r['result'])} for r in db.execute('SELECT * FROM research_runs ORDER BY created_at DESC LIMIT ?',(limit,))]
