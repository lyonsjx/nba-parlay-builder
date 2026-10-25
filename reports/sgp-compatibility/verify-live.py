"""Append one genuine generated SGP shadow observation; never writes the bet journal."""
import json,time,urllib.request,urllib.error,datetime
BASE='http://127.0.0.1:8766'
def request(path,data=None):
 req=urllib.request.Request(BASE+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=40) as r:return json.load(r)
def rejected(data):
 try:request('/api/parlay/optimize',data)
 except urllib.error.HTTPError as e:return e.code==400
 return False
before=request('/api/shadow/report');bets=request('/api/bets');schedule=request('/api/tonight');now=datetime.datetime.now(datetime.timezone.utc)
games=[g for g in schedule['games'] if g['status']==1 and datetime.datetime.fromisoformat(g['startsAt'].replace('Z','+00:00'))>now+datetime.timedelta(minutes=5)]
assert games,'No pregame game available for genuine smoke generation'
scans=before['automatedResearch']['scans']
def coverage(g):return sum(s['gameId']==g['id'] and s['book']=='fanduel' and s['status']=='ready' for s in scans)
g=max(games,key=coverage)
assert rejected({'gameMode':'multi-game'}),'Removed mode was not rejected'
locks=[{'book':'fanduel','gameId':gid,'playerId':'101','metric':m,'threshold':10} for gid,m in [(g['id'],'PTS'),('0022699999','AST')]]
assert rejected({'gameMode':'best-tonight','lockedLegs':locks}),'Mixed-game locks were not rejected'
job=request('/api/parlay/optimize',{'book':'fanduel','gameId':g['id'],'legCount':6,'returnGoal':200})
deadline=time.monotonic()+250
while job['status']=='loading' and time.monotonic()<deadline:
 time.sleep(1);job=request('/api/parlay/jobs/'+job['id'])
assert job['status']=='ready',job
result=job['result'];ticket=result.get('primary');verified=None
if ticket:
 assert len(ticket['legs'])==6 and {l['gameId'] for l in ticket['legs']}=={g['id']} and {l['book'] for l in ticket['legs']}=={'fanduel'}
 verified=request('/api/parlay/verify',{'jobId':job['id'],'ticketId':ticket['id']})
 assert verified['settings']['gameId']==g['id']
 assert verified['legs']==ticket['legs']
 assert abs(result['search']['objectiveValue']-ticket['independentProbability'])<1e-12
post=request('/api/shadow/report');newbets=request('/api/bets');assert [b['id'] for b in bets['bets']]==[b['id'] for b in newbets['bets']]
assert post['automatedResearch']['leaseOwned'] and post['automatedResearch']['error'] is None and post['modelIntegrityError'] is None
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'health':request('/api/health'),'gameId':g['id'],'gameLabel':g['away']['abbreviation']+' @ '+g['home']['abbreviation'],'jobId':job['id'],'status':result['status'],'primaryPresent':bool(ticket),'legCount':len(ticket['legs']) if ticket else None,'allSameGame':bool(ticket) and len({l['gameId'] for l in ticket['legs']})==1,'coverage':job['coverage'],'coverageComplete':job['coverageComplete'],'certification':result['search']['certification'],'backendCopyVerification':bool(verified),'removedMultiGameModeRejected':True,'mixedLocksRejected':True,'betJournalEntriesUnchanged':len(bets['bets']),'shadow':job.get('shadow'),'newExactCohorts':post['exactOptimizer']['cohorts'],'research':{k:post['automatedResearch'][k] for k in ['activeJob','nextWindow','leaseOwned','error']},'modelIntegrityError':post['modelIntegrityError'],'fullJob':job}
evidence=request('/api/parlay/compatibility?book=fanduel&game='+g['id'])
if ticket:
 assert ticket['compatibility']['logicalRedundancies']==0 and not ticket['compatibility']['blocked']
 assert ticket['compatibility']['policy']=='scoped-observations-logical-implications-v1'
 assert result['optimizerVersion']=='sgp-compatibility-branch-bound-v6'
 assert not ticket.get('actualQuote'), 'Unexpected real manual quote; inspect instead of assuming absent'
out.update(compatibility=ticket.get('compatibility') if ticket else None,compatibilityEndpoint=True,feedbackObservationsForGame=len(evidence['evidence']),realSportsbookAcceptanceChecked=False,manualFeedbackWritten=False,wagersPlaced=False,productionJournalWritten=False)
print(json.dumps(out))
