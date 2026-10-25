"""Append-only pricing ledger and bounded derived summaries, separate from forecasts."""
from pathlib import Path
from contextlib import contextmanager
from collections import Counter
import json,sqlite3,uuid,threading,time,math
from pricing_dataset import normalize,encode,digest,stamp,readiness,epoch,FEATURE_SCHEMA,POLICY

class PricingStore:
 def __init__(self,path,clock=stamp):
  self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True);self.clock=clock;self.lock=threading.RLock();self.cached=None;self.cached_at=0;self.local=threading.local()
  with self.db() as db:
   v=db.execute('PRAGMA user_version').fetchone()[0]
   if v not in (0,1):raise ValueError('Unsupported pricing research schema')
   db.executescript('''PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS pricing_observations(id TEXT PRIMARY KEY,source_key TEXT UNIQUE NOT NULL,source_hash TEXT NOT NULL,event_hash TEXT NOT NULL,book TEXT,game_id TEXT,observed_at TEXT,recorded_at TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS pricing_observation_no_update BEFORE UPDATE ON pricing_observations BEGIN SELECT RAISE(ABORT,'Pricing observations are immutable');END;
CREATE TRIGGER IF NOT EXISTS pricing_observation_no_delete BEFORE DELETE ON pricing_observations BEGIN SELECT RAISE(ABORT,'Pricing observations are immutable');END;
CREATE INDEX IF NOT EXISTS pricing_observed_book ON pricing_observations(book,observed_at);
CREATE INDEX IF NOT EXISTS pricing_parent ON pricing_observations(json_extract(payload,'$.supersedesSourceKey'));
CREATE INDEX IF NOT EXISTS pricing_event ON pricing_observations(event_hash);
CREATE TABLE IF NOT EXISTS pricing_samples(id TEXT PRIMARY KEY,book TEXT,game_id TEXT,game_date TEXT,ticket_id TEXT,legs INTEGER,valid_quote INTEGER NOT NULL,comparable INTEGER NOT NULL,eligible INTEGER NOT NULL,active INTEGER NOT NULL,ratio REAL,y REAL,same_player INTEGER NOT NULL,duplicate_of TEXT,correction_of TEXT,conflict INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS pricing_samples_groups ON pricing_samples(active,eligible,book,game_date,game_id);
CREATE TABLE IF NOT EXISTS pricing_sources(name TEXT PRIMARY KEY,cursor INTEGER NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pricing_meta(key TEXT PRIMARY KEY,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pricing_model_status(id TEXT PRIMARY KEY,model_id TEXT NOT NULL,version TEXT NOT NULL,status TEXT NOT NULL,at TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pricing_shadow(id TEXT PRIMARY KEY,model_id TEXT NOT NULL,version TEXT NOT NULL,book TEXT NOT NULL,ticket_id TEXT NOT NULL,predicted_at TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS pricing_shadow_no_update BEFORE UPDATE ON pricing_shadow BEGIN SELECT RAISE(ABORT,'Pricing predictions are immutable');END;
CREATE TRIGGER IF NOT EXISTS pricing_shadow_no_delete BEFORE DELETE ON pricing_shadow BEGIN SELECT RAISE(ABORT,'Pricing predictions are immutable');END;
CREATE TABLE IF NOT EXISTS pricing_evaluations(id TEXT PRIMARY KEY,prediction_id TEXT NOT NULL,observation_id TEXT NOT NULL,evaluated_at TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS pricing_evaluation_no_update BEFORE UPDATE ON pricing_evaluations BEGIN SELECT RAISE(ABORT,'Pricing evaluations are immutable');END;
CREATE TRIGGER IF NOT EXISTS pricing_evaluation_no_delete BEFORE DELETE ON pricing_evaluations BEGIN SELECT RAISE(ABORT,'Pricing evaluations are immutable');END;
CREATE TRIGGER IF NOT EXISTS pricing_status_no_update BEFORE UPDATE ON pricing_model_status BEGIN SELECT RAISE(ABORT,'Pricing model status history is immutable');END;
CREATE TRIGGER IF NOT EXISTS pricing_status_no_delete BEFORE DELETE ON pricing_model_status BEGIN SELECT RAISE(ABORT,'Pricing model status history is immutable');END;
PRAGMA user_version=1;''')
 @contextmanager
 def db(self):
  existing=getattr(self.local,'db',None)
  if existing is not None:
   yield existing;return
  db=sqlite3.connect(self.path,timeout=1);db.row_factory=sqlite3.Row;db.execute('PRAGMA busy_timeout=1000')
  try:
   with db:yield db
  finally:db.close()
 @contextmanager
 def batch(self):
  """One durable commit for bounded source recovery; interactive saves stay FULL."""
  with self.lock:
   with self.db() as db:
    db.execute('BEGIN IMMEDIATE');self.local.db=db
    try:yield
    finally:self.local.db=None
 def get_source(self,key):
  with self.db() as db:r=db.execute('SELECT * FROM pricing_observations WHERE source_key=?',(key,)).fetchone()
  return dict(r) if r else None
 def append(self,raw,key,request_hash=None):
  source_hash=request_hash or digest(raw)
  with self.lock:
   old=self.get_source(key)
   if old:
    if old['source_hash']!=source_hash:raise ValueError('An observation request is immutable; use a new request ID for a correction')
    return {**json.loads(old['payload']),'id':old['id'],'reused':True}
   row=normalize(raw,self.clock());ident=str(uuid.uuid4());row.update(id=ident,sourceKey=key,sourceHash=source_hash,ingestedAt=self.clock())
   # Exact same event referenced by journal/feedback is not independent evidence.
   event=digest([row['book'],row['ticketId'],epoch(row['observedAt']),row['actualPreBoostDecimal'],row['originalQuotedDecimal'],row['quoteBasis'],row['terms']])
   with self.db() as db:
    if not db.in_transaction:db.execute('BEGIN IMMEDIATE')
    prior=db.execute('SELECT id,payload FROM pricing_observations WHERE event_hash=? ORDER BY rowid LIMIT 1',(event,)).fetchone()
    parent=db.execute('SELECT id,payload FROM pricing_observations WHERE source_key=?',(row.get('supersedesSourceKey'),)).fetchone() if row.get('supersedesSourceKey') else None
    if parent:
     previous=json.loads(parent['payload'])
     if previous['book']!=row['book'] or previous['ticketId']!=row['ticketId']:raise ValueError('A correction must identify the same sportsbook and exact contracts')
    active=True;duplicate=None;conflict=False
    if prior:
     p=json.loads(prior['payload']);duplicate=prior['id'];active=False
     price=lambda x:sorted((str(l.get('playerId')),l.get('metric'),l.get('threshold'),l.get('resolvedDecimal')) for l in x['legs'])
     conflict=p['pricingComparable'] and row['pricingComparable'] and price(p)!=price(row)
     if conflict:db.execute('UPDATE pricing_samples SET eligible=0,comparable=0,conflict=1 WHERE id=? OR duplicate_of=?',(prior['id'],prior['id']))
     elif row['trainingEligible'] and not p['trainingEligible']:
      db.execute('UPDATE pricing_samples SET active=0 WHERE id=?',(prior['id'],));active=True
    same_time=db.execute('SELECT o.id,o.payload FROM pricing_observations o JOIN pricing_samples s ON s.id=o.id WHERE s.active=1 AND o.book=? AND o.observed_at=? AND json_extract(o.payload,"$.ticketId")=?',(row['book'],row['observedAt'],row['ticketId'])).fetchall()
    for other in same_time:
     op=json.loads(other['payload'])
     if op['actualPreBoostDecimal'] is not None and row['actualPreBoostDecimal'] is not None and op['actualPreBoostDecimal']!=row['actualPreBoostDecimal'] and (not parent or other['id']!=parent['id']) and op.get('supersedesSourceKey')!=key:
      conflict=True;db.execute('UPDATE pricing_samples SET eligible=0,comparable=0,conflict=1 WHERE id=?',(other['id'],))
    if parent:
     active=True
     db.execute('UPDATE pricing_samples SET active=0 WHERE id=? OR duplicate_of=?',(parent['id'],parent['id']))
    db.execute('INSERT INTO pricing_observations VALUES(?,?,?,?,?,?,?,?,?)',(ident,key,source_hash,event,row['book'],row['gameId'],row['observedAt'],row['recordedAt'],encode(row)))
    eligible=bool(row['trainingEligible'] and not conflict and (not row.get('supersedesSourceKey') or parent))
    db.execute('INSERT INTO pricing_samples VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(ident,row['book'],row['gameId'],row['gameDate'],row['ticketId'],row['legCount'],int(row['validQuote']),int(row['pricingComparable'] and not conflict),int(eligible),int(active),row['ratio'],row['logDiscrepancy'],int(len({l.get('playerId') for l in row['legs']})<row['legCount']),duplicate,parent['id'] if parent else None,int(conflict)))
    # A parent arriving after its correction remains in history, not active data.
    later=db.execute("SELECT o.id FROM pricing_observations o WHERE json_extract(o.payload,'$.supersedesSourceKey')=? LIMIT 1",(key,)).fetchone()
    if later:
     db.execute('UPDATE pricing_samples SET active=0 WHERE id=?',(ident,))
     child=db.execute('SELECT payload FROM pricing_observations WHERE id=?',(later['id'],)).fetchone();c=json.loads(child[0])
     if c['book']==row['book'] and c['ticketId']==row['ticketId']:
      db.execute('UPDATE pricing_samples SET correction_of=?,eligible=CASE WHEN conflict=0 THEN ? ELSE 0 END WHERE id=?',(ident,int(c['trainingEligible']),later['id']))
    chain=db.execute("SELECT payload FROM pricing_meta WHERE key='dataset-chain'").fetchone();previous=json.loads(chain[0]) if chain else {'count':0,'hash':'0'*64}
    db.execute("INSERT OR REPLACE INTO pricing_meta VALUES('dataset-chain',?)",(encode({'count':previous['count']+1,'hash':digest([previous['hash'],source_hash,ident]),'updatedAt':self.clock()}),))
   self.cached=None
  return {**row,'reused':False}
 def rows(self,limit=10000):
  with self.db() as db:
   found=db.execute('SELECT o.payload,s.active,s.eligible,s.comparable,s.duplicate_of,s.correction_of,s.conflict FROM pricing_observations o JOIN pricing_samples s ON s.id=o.id ORDER BY o.observed_at,o.id LIMIT ?',(limit+1,)).fetchall()
  return [{**json.loads(r['payload']),'active':bool(r['active']),'trainingEligible':bool(r['eligible']),'pricingComparable':bool(r['comparable']),'duplicateOf':r['duplicate_of'],'correctionOf':r['correction_of'],'referenceConflict':bool(r['conflict'])} for r in found[:limit]],len(found)>limit
 def report(self):
  with self.lock:
   if self.cached is not None and time.monotonic()-self.cached_at<15:return self.cached
   with self.db() as db:
    counts=dict(db.execute('SELECT COUNT(*) observations,COALESCE(SUM(active*valid_quote),0) exactQuotes,COALESCE(SUM(active*comparable),0) comparisons,COALESCE(SUM(active*eligible),0) trainable,COALESCE(SUM(duplicate_of IS NOT NULL),0) duplicateReferences,COALESCE(SUM(correction_of IS NOT NULL),0) corrections,COUNT(DISTINCT CASE WHEN active=1 AND comparable=1 THEN game_id END) games,COUNT(DISTINCT CASE WHEN active=1 AND comparable=1 THEN game_date END) dates FROM pricing_samples').fetchone())
    books=[dict(r) for r in db.execute('SELECT book,COUNT(*) observations,SUM(active*valid_quote) exactQuotes,SUM(active*comparable) comparisons,SUM(active*eligible) trainable,COUNT(DISTINCT CASE WHEN active=1 AND comparable=1 THEN game_id END) games,AVG(CASE WHEN active=1 AND comparable=1 THEN ratio END) meanRatio,AVG(CASE WHEN active=1 AND comparable=1 THEN y END) meanLogDiscrepancy FROM pricing_samples GROUP BY book')]
    current=db.execute('SELECT o.payload,s.active,s.eligible,s.comparable,s.duplicate_of,s.correction_of,s.conflict FROM pricing_observations o JOIN pricing_samples s ON s.id=o.id ORDER BY o.rowid DESC LIMIT 100').fetchall()
    grouped=[dict(r) for r in db.execute('SELECT book,game_id,game_date,COUNT(*) quotes FROM pricing_samples WHERE active=1 AND eligible=1 AND game_date<? GROUP BY book,game_id,game_date',(POLICY['futureReservedFrom'],))]
    source=[{'name':r['name'],'cursor':r['cursor'],**json.loads(r['payload'])} for r in db.execute('SELECT * FROM pricing_sources')]
    chain=db.execute("SELECT payload FROM pricing_meta WHERE key='dataset-chain'").fetchone()
    registry=[dict(r) for r in db.execute('SELECT model_id,version,status,at FROM pricing_model_status ORDER BY at DESC LIMIT 25')]
    shadow=dict(db.execute('SELECT COUNT(*) predictions FROM pricing_shadow').fetchone());shadow['evaluations']=db.execute('SELECT COUNT(*) FROM pricing_evaluations').fetchone()[0]
    shadow['awaitingActualQuote']=db.execute('SELECT COUNT(*) FROM pricing_shadow p WHERE NOT EXISTS(SELECT 1 FROM pricing_evaluations e WHERE e.prediction_id=p.id)').fetchone()[0]
    performance={'independence':dict(db.execute('SELECT COUNT(*) n,AVG(ABS(y)) maeLogOdds,AVG(ABS(1.0/ratio-1))*100 meanAbsolutePercentageError FROM pricing_samples WHERE active=1 AND comparable=1').fetchone()),'pricingShadow':dict(db.execute("SELECT COUNT(*) n,AVG(json_extract(payload,'$.absoluteLogError')) maeLogOdds,AVG(json_extract(payload,'$.intervalCovered')) intervalCoverage FROM pricing_evaluations WHERE rowid IN(SELECT MAX(rowid) FROM pricing_evaluations GROUP BY prediction_id)").fetchone()),'note':'Observed quote errors only; not calibrated effectiveness or independent ticket evidence. Latest evaluation per pricing prediction; no missing quote is scored.'}
    gaps=[dict(r) for r in db.execute('SELECT book,legs,same_player,COUNT(*) quotes FROM pricing_samples WHERE active=1 AND comparable=1 GROUP BY book,legs,same_player')]
   # Readiness uses indexed game aggregates instead of loading all observation JSON.
   proxy=[{'book':g['book'],'gameId':g['game_id'],'gameDate':g['game_date'],'trainingEligible':True,'weight':g['quotes']} for g in grouped]
   ready=readiness(proxy);history=[{**json.loads(r['payload']),'active':bool(r['active']),'trainingEligible':bool(r['eligible']),'pricingComparable':bool(r['comparable']),'duplicateOf':r['duplicate_of'],'correctionOf':r['correction_of'],'referenceConflict':bool(r['conflict'])} for r in current]
   values=[r['ratio'] for r in history if r['active'] and r['pricingComparable'] and r['ratio'] is not None];issues=Counter(code for r in history for code in r['issues'])
   stats={'meanRatio':sum(v['meanRatio']*v['comparisons'] for v in books if v['comparisons'])/counts['comparisons'] if counts['comparisons'] else None,'meanLogDiscrepancy':sum(v['meanLogDiscrepancy']*v['comparisons'] for v in books if v['comparisons'])/counts['comparisons'] if counts['comparisons'] else None}
   health='unknown' if len(source)<3 else 'degraded' if any(s.get('error') for s in source) else 'catching-up' if any(s.get('more') for s in source) else 'waiting-for-maintenance' if any(epoch(self.clock())-epoch(s.get('checkedAt'))>600 for s in source) else 'current'
   r={'version':'adaptive-sgp-pricing-v1','generatedAt':self.clock(),'counts':counts,'byBook':books,'statistics':stats,'readiness':ready,'modelStatus':'Collecting evidence' if not registry else 'Research artifacts only','models':registry,'shadow':shadow,'performance':performance,'history':history,'quality':dict(issues),'qualityScope':'Latest 100 saved observations; source-ledger totals are separate','structureCoverage':gaps,'sources':source,'health':health,'datasetChain':json.loads(chain[0]) if chain else None,'featureSchema':FEATURE_SCHEMA,'productionPricingActive':False,'probabilityModelsChanged':False,'optimizerChanged':False,'automaticallyTraining':False,'actualQuotesAuthoritative':True,'explanation':'Actual quotes are user observations. Adjustment predictions remain research-only. Similar tickets from one game are grouped, not independent samples.'}
   self.cached=r;self.cached_at=time.monotonic();return r
 def source(self,name):
  with self.db() as db:r=db.execute('SELECT cursor FROM pricing_sources WHERE name=?',(name,)).fetchone()
  return r['cursor'] if r else 0
 def checkpoint(self,name,cursor,**status):
  value={'checkedAt':self.clock(),**status}
  with self.db() as db:
   old=db.execute('SELECT cursor,payload FROM pricing_sources WHERE name=?',(name,)).fetchone()
   if old:
    previous=json.loads(old['payload'])
    if old['cursor']==cursor and all(previous.get(k)==v for k,v in status.items()) and epoch(value['checkedAt'])-epoch(previous['checkedAt'])<300:return
   db.execute('INSERT OR REPLACE INTO pricing_sources VALUES(?,?,?)',(name,cursor,encode(value)))
  self.cached=None
