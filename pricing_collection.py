"""Small informative quote checks from existing completed Lab tickets only."""
from datetime import datetime,timezone
from pricing_dataset import epoch,digest

def quote_checks(report,lab,now=None):
 now=now if now is not None else (lab.clock().timestamp() if lab and hasattr(lab,'clock') else datetime.now(timezone.utc).timestamp());scope=getattr(lab,'selection',None)
 if not scope:return []
 book,game=scope;cached=lab.report(book,game)
 if cached.get('stale') or not cached.get('run'):return []
 run=cached['run'];result=run['games'][0]['result'];candidates=[result.get('primary'),*result.get('alternatives',[])];coverage=report.get('structureCoverage',[]);seen=set();out=[]
 for t in candidates:
  if not t or t['id'] in seen:continue
  seen.add(t['id']);legs=t['legs']
  if not 2<=len(legs)<=8 or any(l.get('book')!=book or l.get('gameId')!=game or epoch(l.get('startsAt')) is None or epoch(l['startsAt'])<=now or epoch(l.get('checkedAt') or l.get('updatedAt')) is None or not 0<=now-epoch(l.get('checkedAt') or l.get('updatedAt'))<=900 for l in legs):continue
  same=len({l.get('playerId') for l in legs})<len(legs);n=sum(c['quotes'] for c in coverage if c['book']==book and c['legs']==len(legs) and bool(c['same_player'])==same)
  reasons=[str(len(legs))+'-leg '+book+' tickets have '+str(n)+' comparable saved quotes']
  if same:reasons.append('Same-player category relationships are underrepresented')
  out.append({'jobId':run['id'],'ticketId':t['id'],'book':book,'gameId':game,'legs':[{'name':l.get('name'),'playerId':l['playerId'],'metric':l['metric'],'threshold':l['threshold']} for l in legs],'reasons':reasons,'coverageCount':n,'samplingOrigin':'research-requested','note':'Optional price check only. No wager is requested or assumed; no quoted price is invented.'})
 return sorted(out,key=lambda v:(v['coverageCount'],v['ticketId']))[:3]
