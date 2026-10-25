"""Incremental read-only source recovery. Never reads settlements or retrains."""
from contextlib import closing
from pathlib import Path
import sqlite3,json,time
from pricing_dataset import clean_legs,digest,stamp,epoch

def compatibility_rows(e,origin='legacy-unknown'):
 out=[]
 for part in ('full','base'):
  q=e.get('quote' if part=='full' else 'baseQuote')
  if part=='base' and not q:continue
  q=q or {};terms=q.get('terms') or e.get('terms') or {};key='compatibility:'+e['id']+':'+part
  out.append((key,{'book':q.get('book',e.get('book')),'ticketId':q.get('ticketId',e.get('ticketId')),'legs':q.get('legs',e.get('legs',[])),'american':q.get('american'),'observedAt':q.get('observedAt',e.get('observedAt')),'recordedAt':e.get('recordedAt'),'sourceType':q.get('sourceType',e.get('sourceType')),'status':e.get('status') if part=='full' else 'accepted','allLegsAccepted':q.get('allLegsAccepted') is True and (part=='full' or q.get('termsConfirmed') is True),'terms':terms,'quoteBasis':q.get('quoteBasis','pre-boost'),'promotionTermsConfirmed':q.get('promotionTermsConfirmed',False),'sampleOrigin':e.get('sampleOrigin',origin),'supersedesSourceKey':('compatibility:'+e['supersedes']+':'+part) if e.get('supersedes') else None,'context':e.get('pricingContext',{})}))
 return out

def wager_row(b):
 q=b.get('quoteObservation') or {};legs=q.get('legs') or b.get('legs') or [];book=b.get('book') or (legs[0].get('book') if legs else None)
 return 'wager:'+str(b['id']),{'book':book,'ticketId':q.get('ticketId'),'legs':legs,'american':q.get('american',b.get('quotedAmerican')),'observedAt':q.get('observedAt'),'recordedAt':b.get('createdAt'),'sourceType':q.get('sourceType','unknown'),'status':'accepted' if q.get('allLegsAccepted') and not q.get('needsCheck') else 'unknown','allLegsAccepted':q.get('allLegsAccepted') is True and not q.get('needsCheck'),'terms':q.get('terms',{'stake':b.get('stake'),'boost':b.get('boostPercent'),'funding':b.get('funding','cash'),'bonusStakeReturned':b.get('bonusStakeReturned',False)}),'quoteBasis':q.get('quoteBasis','pre-boost'),'sampleOrigin':'user-selected'}

def shadow_row(q,legs=None):
 return 'legacy-shadow:'+str(q.get('quoteId',q.get('id'))),{'book':q.get('book'),'legs':legs or q.get('contracts',[]),'american':q.get('american'),'observedAt':q.get('receivedAt'),'recordedAt':q.get('receivedAt'),'sourceType':'user-observation','status':'unknown','allLegsAccepted':False,'terms':{'stake':q.get('stake'),'boost':q.get('boost'),'funding':'cash','bonusStakeReturned':False},'quoteBasis':'pre-boost','sampleOrigin':'legacy-unknown'}

class PricingArchive:
 def __init__(self,root,store):self.root=Path(root);self.store=store;self.active=False;self.next_at=0
 def due(self):return time.monotonic()>=self.next_at
 def maintain(self):
  if self.active:return
  self.active=True;deadline=time.monotonic()+.25
  try:
   for name,table,kind in [('sgp_compatibility.sqlite3','observations','compatibility'),('bets.sqlite3','bets','wager'),('shadow_forecasts.sqlite3','quotes','legacy-shadow')]:
    path=self.root/'data'/name;cursor=self.store.source(kind);initial_cursor=cursor;processed=0
    if not path.is_file():self.store.checkpoint(kind,cursor,error='Source unavailable; no historical observations invented',more=False);continue
    try:
     with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.1)) as db:
      db.execute('PRAGMA query_only=ON')
      if kind=='wager':rows=db.execute('SELECT rowid,id,created_at,payload FROM bets WHERE rowid>? ORDER BY rowid LIMIT 26',(cursor,)).fetchall()
      else:rows=db.execute('SELECT rowid,id,payload FROM '+table+' WHERE rowid>? ORDER BY rowid LIMIT 26',(cursor,)).fetchall()
     with self.store.batch():
      for row in rows[:25]:
       if time.monotonic()>deadline:break
       d=json.loads(row[-1]);d['id']=row[1]
       if kind=='wager':d['createdAt']=row[2]
       converted=compatibility_rows(d) if kind=='compatibility' else [wager_row(d)] if kind=='wager' else [shadow_row(d)]
       for key,v in converted:
        if not self.store.get_source(key):self.store.append(v,key)
       cursor=row[0];processed+=1
      self.store.checkpoint(kind,cursor,more=len(rows)>processed,error=None)
    except (sqlite3.Error,OSError,ValueError,TypeError,KeyError) as e:self.store.checkpoint(kind,initial_cursor,error='Source recovery failed at '+kind+' ('+type(e).__name__+')',more=True)
  finally:self.active=False;self.next_at=time.monotonic()+30

class PricingMaintenance:
 def __init__(self,previous,archive):self.previous=previous;self.archive=archive
 def due(self):return bool(self.previous and self.previous.due()) or self.archive.due()
 def maintain(self):
  if self.previous and self.previous.due():self.previous.maintain()
  if self.archive.due():self.archive.maintain()
