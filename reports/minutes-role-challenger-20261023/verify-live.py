import urllib.request,json,time,datetime
root='http://127.0.0.1:8766'
def get(path):
 with urllib.request.urlopen(root+path,timeout=30) as r:return json.load(r)
def post(path,data):
 req=urllib.request.Request(root+path,data=json.dumps(data).encode(),headers={'Content-Type':'application/json','Origin':root})
 with urllib.request.urlopen(req,timeout=30) as r:return json.load(r)
before=get('/api/bets');now=datetime.datetime.now(datetime.timezone.utc);s=get('/api/tonight')
games=[g for g in s['games'] if g['status']==1 and datetime.datetime.fromisoformat(g['startsAt'].replace('Z','+00:00'))>now+datetime.timedelta(minutes=15)]
assert games,'No sufficiently future pregame matchup for the live check'
g=games[0];job=post('/api/parlay/optimize',{'book':'fanduel','gameId':g['id'],'gameMode':'same-game','stake':25,'returnGoal':200,'legCount':6});deadline=time.monotonic()+220
while job['status']=='loading' and time.monotonic()<deadline:
 time.sleep(1);job=get('/api/parlay/jobs/'+job['id'])
assert job['status']=='ready',job.get('error')
shadow=job.get('shadow');assert shadow and shadow['stored']>0,{'resultStatus':job['result']['status'],'shadow':shadow}
report=get('/api/shadow/report')['exactOptimizer'];assert report['primary']>0 and report['modelError'] is None
assert all(r['status']=='saved' for r in shadow['receipts'])
print(json.dumps({'liveGeneration':True,'gameId':g['id'],'gameLabel':g['away']['abbreviation']+' @ '+g['home']['abbreviation'],'jobId':job['id'],'optimizerVersion':job['result']['optimizerVersion'],'resultStatus':job['result']['status'],'generatedTicketsSaved':shadow['stored'],'challengerSupportedTickets':shadow['supported'],'receipts':shadow['receipts'],'exactReport':report,'betLoggingEndpointCalled':False,'beforeJournalCount':len(before['bets']),'afterJournalCount':len(get('/api/bets')['bets'])}))
