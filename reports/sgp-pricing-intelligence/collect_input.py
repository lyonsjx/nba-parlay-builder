"""Run over ssh stdin to export read-only, sanitized source evidence."""
import json,sqlite3,hashlib,gzip,base64,math,sys
from contextlib import closing
from pathlib import Path
from datetime import datetime,timezone
root=Path('/home/lyonsjx/apps/courtside');data=root/'data';sys.path.insert(0,str(root))
from sgp_feedback import ticket_id
def rows(name,table,cols='*'):
 path=data/name
 if not path.exists():return []
 with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
  db.row_factory=sqlite3.Row
  if not db.execute('SELECT 1 FROM sqlite_master WHERE name=?',(table,)).fetchone():return []
  return [dict(r) for r in db.execute('SELECT '+cols+' FROM '+table+' ORDER BY rowid DESC LIMIT 10001')]
obs=rows('sgp_compatibility.sqlite3','observations','payload');contexts=rows('sgp_pricing_context.sqlite3','quote_context','payload');bets=rows('bets.sqlite3','bets','id,created_at,archived,payload');quotes=rows('shadow_forecasts.sqlite3','quotes','id,payload');fields="id,json_extract(payload,'$.book') AS book,json_extract(payload,'$.predictedAt') AS predicted_at,json_extract(payload,'$.legs') AS legs,json_extract(payload,'$.payout.actualQuote') AS quote";forecasts=rows('shadow_forecasts.sqlite3','forecasts',fields)+rows('exact_shadow.sqlite3','forecasts',fields)
clean=[]
for row in bets:
 d=json.loads(row['payload']);keys=('book','legs','quotedAmerican','quoteObservation','priceSource','baseDecimal','stake','boostPercent','funding','bonusStakeReturned')
 clean.append({**{k:d[k] for k in keys if k in d},'id':row['id'],'createdAt':row['created_at'],'archived':bool(row['archived'])})
def compact(r):
 legs=json.loads(r['legs'] or '[]');keys=('book','gameId','playerId','name','metric','threshold','american','decimal','checkedAt','priceStale','offerUnavailable','startsAt','gameStatus')
 return {'sourceId':r['id'],'book':r['book'],'predictedAt':r['predicted_at'],'legs':[{**{k:l[k] for k in keys if k in l},'recommendation':{'estimatedHit':l.get('recommendation',{}).get('estimatedHit')}} for l in legs],'payout':{'actualQuote':json.loads(r['quote']) if r['quote'] else None}}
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
payload={'capturedAt':datetime.now(timezone.utc).isoformat(),'compatibility':[json.loads(r['payload']) for r in obs],
 'contexts':[json.loads(r['payload']) for r in contexts],'bets':clean,'shadowQuotes':[{'id':r['id'],**json.loads(r['payload'])} for r in quotes],
 'forecasts':[compact(r) for r in forecasts],
 'limits':{'maximumPerTable':10000,'truncated':any(len(r)>10000 for r in (obs,contexts,bets,quotes,forecasts))},'privacy':'read-only exports; wager notes and settlements excluded'}
payload['marginalContexts'],truncated=archived_contexts(payload,data/'forecasts.sqlite3');payload['limits']['probabilityContextsTruncated']=truncated
payload=json.dumps(payload,allow_nan=False)
print(base64.b64encode(gzip.compress(payload.encode())).decode())
