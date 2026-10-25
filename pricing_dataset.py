"""Canonical quote-time pricing evidence. No NBA outcomes, feed calls or inference."""
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from collections import Counter
import hashlib,json,math,re,itertools
from points import decimal_odds
from sgp_feedback import ticket_id
VERSION='pricing-evidence-v1'
METRICS=('PTS','REB','AST','FG3M','PRA','PR','PA','RA','STL','BLK','TOV')
ORIGINS={'user-selected','optimizer-generated','research-requested','legacy-unknown'}
FEATURE_SCHEMA='pricing-ticket-structure-v1'
POLICY={'version':'pricing-readiness-v1','minimumQuotes':120,'minimumGames':40,'minimumDates':20,'minimumBookQuotes':40,'minimumBookGames':15,'minimumBookDates':8,'minimumTrainGames':20,'minimumValidationGames':10,'minimumEvaluationGames':10,'minimumEvaluationDates':8,'treeQuotes':500,'treeGames':100,'treeDates':40,'minimumNewGamesForRetrain':10,'futureReservedFrom':'2026-11-25','seed':20261025,'nominalInterval':.9,'bootstrapReplicates':500,'warning':'Initial operating evidence floors, not a statistical guarantee. Manual research training on Black-Box only; no automatic activation.'}
def stamp():return datetime.now(timezone.utc).isoformat()
def encode(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(v):return hashlib.sha256(encode(v).encode()).hexdigest()
def finite(v):return type(v) in (int,float) and math.isfinite(v)
def epoch(v):
 try:
  d=datetime.fromisoformat(str(v).replace('Z','+00:00'))
  return d.timestamp() if d.tzinfo else None
 except (ValueError,TypeError,OverflowError):return None
def number(v):
 try:v=float(str(v).replace(',',''))
 except (ValueError,TypeError):return None
 return v if math.isfinite(v) else None
LEG_FIELDS=('id','book','gameId','playerId','name','team','teamId','metric','threshold','american','decimal','checkedAt','updatedAt','startsAt','gameStatus','priceStale','offerUnavailable','identityStatus','identityVersion','identityMethod','sourceProvider','sourceFixtureId','sourceMarketId','sourceSelectionId')
def clean_legs(legs):
 out=[]
 for l in (legs or [])[:20]:
  if not isinstance(l,dict):continue
  r={k:l[k] for k in LEG_FIELDS if k in l}
  m=l.get('recommendation') or {}
  r['evidence']={k:m.get(k) for k in ('effectiveGames','priorGames','currentSeason','asOfDate','version') if k in m}
  out.append(r)
 return out

def recover_preboost(actual,terms,basis,confirmed):
 if basis=='pre-boost':return actual,'original-pre-boost'
 if basis!='post-boost' or confirmed is not True:raise ValueError('Post-boost recovery requires confirmed promotion terms')
 b=number(terms.get('boost'));stake=number(terms.get('stake'));cap=terms.get('bonusCap')
 if b is None or not 0<=b<=10000 or stake is None or stake<=0 or terms.get('funding','cash')!='cash':raise ValueError('Unrecoverable promotion terms')
 if cap is not None and (not finite(cap) or cap<0):raise ValueError('Invalid bonus cap')
 rate=b/100;uncapped=(actual+rate)/(1+rate)
 pre=actual-cap/stake if cap is not None and stake*(uncapped-1)*rate>cap else uncapped
 if not finite(pre) or pre<=1:raise ValueError('Invalid recovered price')
 forward=pre+(min(stake*(pre-1)*rate,cap) if cap is not None else stake*(pre-1)*rate)/stake
 if abs(forward-actual)>1e-8:raise ValueError('Promotion recovery failed')
 return pre,'verified-inverse-profit-boost-with-cap' if cap is not None else 'verified-inverse-profit-boost'

def features(legs,context=None):
 """Only explicit quote-time fields. Missing metadata remains missing."""
 context=context or {};n=len(legs);players=Counter(str(l.get('playerId')) for l in legs);teams=[str(l.get('team')) for l in legs if l.get('identityStatus')=='verified' and l.get('team')];allteams=len(teams)==n
 f={'legCount':n,'uniquePlayers':len(players),'uniqueTeams':len(set(teams)) if allteams else None,'samePlayerExtraSelections':n-len(players),'samePlayerPairs':sum(c*(c-1)//2 for c in players.values()),'sameTeamDifferentPlayerPairs':None,'opposingTeamPairs':None,'teamConcentration':max(Counter(teams).values())/n if n and allteams else None,'logicalPointsThrees':0,'duplicatePlayerStat':sum(v-1 for v in Counter((str(l.get('playerId')),l.get('metric')) for l in legs).values())}
 for m in METRICS:
  ls=[l for l in legs if l.get('metric')==m];thresholds=[l['threshold'] for l in ls if finite(l.get('threshold'))];f['count_'+m]=len(ls);f['thresholdMean_'+m]=sum(thresholds)/len(thresholds) if thresholds else None
 for a,b in itertools.combinations(('PTS','REB','AST','FG3M'),2):f['samePlayer_'+a+'_'+b]=0
 sameTeam=opposing=0
 for a,b in itertools.combinations(legs,2):
  same=str(a.get('playerId'))==str(b.get('playerId'));pair=sorted([a.get('metric',''),b.get('metric','')],key=lambda m:METRICS.index(m) if m in METRICS else 99)
  key='samePlayer_'+'_'.join(pair)
  if same and key in f:f[key]+=1
  if same and set(pair)=={'PTS','FG3M'}:
   pts=a if a['metric']=='PTS' else b;three=b if a['metric']=='PTS' else a
   if finite(pts.get('threshold')) and finite(three.get('threshold')) and three['threshold']*3>=pts['threshold']:f['logicalPointsThrees']+=1
  if allteams:
   sameTeam+=int(not same and a.get('team')==b.get('team'));opposing+=int(a.get('team')!=b.get('team'))
 if allteams:f.update(sameTeamDifferentPlayerPairs=sameTeam,opposingTeamPairs=opposing)
 odds=[l.get('resolvedDecimal') for l in legs]
 for prefix,values in [('logOdds',[math.log(x) for x in odds] if all(finite(x) and x>1 for x in odds) else []),('implied',[1/x for x in odds] if all(finite(x) and x>1 for x in odds) else [])]:
  avg=sum(values)/len(values) if values else None
  f.update({prefix+'Min':min(values) if values else None,prefix+'Max':max(values) if values else None,prefix+'Mean':avg,prefix+'SD':math.sqrt(sum((v-avg)**2 for v in values)/len(values)) if values else None})
 evidence=[l.get('evidence',{}).get('effectiveGames') for l in legs];f['meanLogEvidence']=sum(math.log1p(x) for x in evidence)/n if n and all(finite(x) and x>=0 for x in evidence) else None
 ages=[l.get('priceAgeSeconds') for l in legs];f['maxPriceAgeSeconds']=max(ages) if ages and all(finite(v) for v in ages) else None
 f['coverageVerified']=1 if context.get('coverageComplete') is True else 0
 f['bookFanDuel']=int(legs and legs[0].get('book')=='fanduel');f['bookBet365']=int(legs and legs[0].get('book')=='bet365')
 return f

def normalize(raw,now=None):
 now=now or stamp();at=epoch(raw.get('observedAt'));recorded=raw.get('recordedAt') or now;legs=clean_legs(raw.get('legs'));issues=[];blocking=[]
 def issue(code,block=True):
  if code not in issues:issues.append(code)
  if block and code not in blocking:blocking.append(code)
 book=raw.get('book');contracts_ok=2<=len(legs)<=20 and book in ('fanduel','bet365') and all(l.get('book')==book and re.fullmatch(r'\d{10}',str(l.get('gameId',''))) and re.fullmatch(r'\d{1,8}',str(l.get('playerId',''))) and l.get('metric') in METRICS and finite(l.get('threshold')) and l['threshold']>0 for l in legs) and len({l.get('gameId') for l in legs})==1
 identity=ticket_id(legs) if contracts_ok else None
 if len({(str(l.get('playerId')),l.get('metric'),l.get('threshold')) for l in legs})!=len(legs):issue('duplicate-contracts')
 if not contracts_ok:issue('invalid-or-mixed-contracts')
 elif raw.get('ticketId') and raw['ticketId']!=identity:issue('ticket-identity-mismatch')
 if at is None:issue('missing-quote-time')
 elif epoch(now) is not None and at>epoch(now):issue('future-quote-time')
 if raw.get('allLegsAccepted') is not True or raw.get('status','unknown') not in ('accepted','redundant'):issue('rejected-or-acceptance-unconfirmed')
 terms={k:(raw.get('terms') or {}).get(k) for k in ('stake','boost','funding','bonusStakeReturned','bonusCap')}
 for key in ('stake','boost','bonusCap'):
  if terms[key] is not None:terms[key]=number(terms[key])
 basis=raw.get('quoteBasis','unknown');actual=pre=None;recovery=None
 try:
  american=number(raw.get('american'))
  if american is None or not american.is_integer() or abs(american)>10000000:raise ValueError()
  actual=decimal_odds(american);pre,recovery=recover_preboost(actual,terms,basis,raw.get('promotionTermsConfirmed'))
 except (ValueError,TypeError,OverflowError):issue('invalid-or-unrecoverable-quote')
 if 'rejected-or-acceptance-unconfirmed' in issues:pre=None;recovery='reported-price-unconfirmed'
 tips=[epoch(l.get('startsAt')) for l in legs];gameDate=datetime.fromtimestamp(tips[0],ZoneInfo('America/Toronto')).date().isoformat() if tips and tips[0] is not None and all(t==tips[0] for t in tips) else None
 if not gameDate:issue('game-time-unverified')
 elif at is not None and tips[0]<=at:issue('not-pregame')
 if epoch(recorded) is None or at is not None and epoch(recorded) is not None and epoch(recorded)+120<at:issue('inconsistent-record-time')
 valid_quote=not blocking
 sourceMismatch=False
 for l in legs:
  dec=l.get('decimal');american=number(l.get('american'));derived=None
  try:derived=decimal_odds(american) if american is not None else None
  except (ValueError,TypeError):issue('invalid-individual-american')
  if dec is not None and (not finite(dec) or dec<=1):issue('invalid-individual-decimal');dec=None
  if dec is not None and derived is not None:
   expected=100*(dec-1) if dec>=2 else -100/(dec-1)
   if abs(expected-american)>.51:issue('inconsistent-individual-prices');sourceMismatch=True
  l['resolvedDecimal']=dec or derived
  evidence=l.get('evidence') or {};asof=evidence.get('asOfDate');quote_date=datetime.fromtimestamp(at,timezone.utc).date().isoformat() if at is not None else None
  if evidence and (not asof or not quote_date or str(asof)>=quote_date):l['evidence']={};issue('unverified-model-evidence-discarded',False)
  if not finite(l['resolvedDecimal']) or l['resolvedDecimal']<=1:issue('missing-individual-price')
  checked=epoch(l.get('checkedAt'));updated=epoch(l.get('updatedAt'));l['priceAgeSeconds']=at-checked if at is not None and checked is not None else None
  if checked is None or at is None:issue('missing-price-time')
  elif checked>at or updated is not None and updated>at:issue('later-price-not-available-at-quote')
  elif at-checked>900 or l.get('priceStale'):issue('stale-individual-price')
  if l.get('offerUnavailable'):issue('suspended-offer')
 if not 2<=len(legs)<=8:issue('unsupported-model-leg-count')
 comparable=valid_quote and not blocking
 if any(l.get('identityStatus')!='verified' or not l.get('team') for l in legs):issue('identity-or-team-unverified')
 if raw.get('context',{}).get('capturedAt') and (epoch(raw['context']['capturedAt']) is None or at is None or epoch(raw['context']['capturedAt'])>at):issue('later-context-discarded',False);context={}
 else:context=raw.get('context',{})
 if context.get('coverageComplete') is not True:issue('market-coverage-unknown',False)
 product=math.prod(l['resolvedDecimal'] for l in legs) if legs and all(finite(l.get('resolvedDecimal')) and l['resolvedDecimal']>1 for l in legs) else None
 ratio=pre/product if pre and product and finite(product) else None;y=math.log(pre)-sum(math.log(l['resolvedDecimal']) for l in legs) if ratio is not None else None
 if ratio is not None and not .05<=ratio<=5:issue('extreme-ratio-review',False)
 if sourceMismatch:comparable=False
 # Numeric descriptive comparisons can exist without verified team/identity metadata.
 eligible=comparable and not blocking
 fields=features(legs,context);return {'schemaVersion':VERSION,'featureSchema':FEATURE_SCHEMA,'book':book,'ticketId':identity,'gameId':legs[0].get('gameId') if contracts_ok else None,'gameDate':gameDate,'observedAt':raw.get('observedAt'),'recordedAt':recorded,'legs':legs,'legCount':len(legs),'quotedAmerican':raw.get('american'),'originalQuotedDecimal':actual,'actualPreBoostDecimal':pre,'quoteBasis':basis,'recovery':recovery,'terms':terms,'sourceType':raw.get('sourceType','unknown'),'sampleOrigin':raw.get('sampleOrigin') if raw.get('sampleOrigin') in ORIGINS else 'legacy-unknown','verificationStatus':'user-confirmed' if raw.get('allLegsAccepted') and raw.get('sourceType')=='user-observation' else 'unconfirmed','compatibilityStatus':raw.get('status','unknown'),'individualProduct':product,'ratio':ratio,'logDiscrepancy':y,'features':fields,'featureHash':digest(fields),'context':context,'issues':issues,'validQuote':valid_quote,'pricingComparable':comparable,'trainingEligible':eligible,'supersedesSourceKey':raw.get('supersedesSourceKey'),'selectionCaveat':'Quotes reflect user/optimizer/research selection; no random sportsbook sample is claimed.'}

def readiness(rows):
 eligible=[r for r in rows if r.get('active',True) and r.get('trainingEligible') and r.get('gameDate') and r['gameDate']<POLICY['futureReservedFrom']];games={r['gameId'] for r in eligible};dates={r['gameDate'] for r in eligible};books={}
 for book in ('fanduel','bet365'):
  a=[r for r in eligible if r['book']==book];g=len({r['gameId'] for r in a});d=len({r['gameDate'] for r in a});books[book]={'quotes':sum(r.get('weight',1) for r in a),'games':g,'dates':d,'eligible':sum(r.get('weight',1) for r in a)>=POLICY['minimumBookQuotes'] and g>=POLICY['minimumBookGames'] and d>=POLICY['minimumBookDates']}
 gaps=[]
 for k,n,need in [('qualified quotes',sum(r.get('weight',1) for r in eligible),POLICY['minimumQuotes']),('independent games',len(games),POLICY['minimumGames']),('game dates',len(dates),POLICY['minimumDates'])]:
  if n<need:gaps.append(f'{n}/{need} {k}')
 if not any(v['eligible'] for v in books.values()):gaps.append('No sportsbook meets its separate evidence floor')
 return {'status':'eligible-for-offline-research' if not gaps else 'collecting-evidence','trainingEligible':not gaps,'quotes':sum(r.get('weight',1) for r in eligible),'games':len(games),'dates':len(dates),'byBook':books,'gaps':gaps,'policy':POLICY,'trainAutomatically':False,'productionActive':False,'shadowActive':False}
