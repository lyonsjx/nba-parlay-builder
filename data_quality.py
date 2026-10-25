"""Input validation and bounded, transition-only diagnostics; no probability model."""
from collections import Counter, deque
from datetime import datetime, timezone
from pathlib import Path
import copy, hashlib, json, logging, math, re, threading, time

VERSION = 'data-quality-v1'
STATUSES = ('healthy', 'unknown', 'incomplete', 'degraded', 'unavailable')
LOGGER = logging.getLogger('courtside.data_quality')

def now(): return datetime.now(timezone.utc).isoformat()
def epoch(value):
    try:
        stamp = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return stamp.timestamp() if stamp.tzinfo else None
    except (ValueError, TypeError, OverflowError): return None
def finite(value): return type(value) in (int, float) and math.isfinite(value)
def aggregate(statuses):
    values = list(statuses)
    return max(values, key=STATUSES.index) if values else 'unknown'
def issue(code, stage, message, confirmed=False):
    return dict(code=code, stage=stage, message=message, confirmed=confirmed)

class Events:
    """One memory ring; repeat transitions are silent. systemd captures stderr."""
    def __init__(self): self.lock=threading.Lock(); self.items=deque(maxlen=128); self.last={}
    def record(self, scope, stage, status, codes=(), **metadata):
        # Only structured metadata from callers, never exception messages/URLs/keys.
        safe={k:v for k,v in metadata.items() if k in ('exceptionType','sourceHash','sourceAt','snapshotId','count','attempt','runId')}
        signature=(status,tuple(sorted(set(codes))))
        with self.lock:
            previous=self.last.get((scope,stage))
            if previous==signature:return
            self.last[(scope,stage)]=signature
            if len(self.last)>4096:self.last.pop(next(iter(self.last)))
            if previous is None and status=='healthy':return
            item=dict(at=now(),scope=scope,stage=stage,status=status,codes=list(signature[1]),**safe);self.items.append(item)
        LOGGER.warning('COURTSIDE_DATA_QUALITY %s',json.dumps(item,sort_keys=True))
    def recent(self):
        with self.lock:return copy.deepcopy(list(self.items)[-40:])

EVENTS=Events()

def contract(row): return (str(row.get('book')),str(row.get('gameId')),str(row.get('playerId') or row.get('sportsbookName') or row.get('name')),str(row.get('metric')),str(row.get('threshold')))

def row_issues(row, game, *, metric=None, book=None, at=None):
    """Unknowns do not certify quality; only confirmed invalidity blocks inference."""
    at=time.time() if at is None else at; errors=[]
    gid=str(game.get('id','')); teams={game.get(s,{}).get('abbreviation') for s in ('home','away')}-{None,''}
    if not re.fullmatch(r'\d{10}',gid) or str(row.get('gameId',gid))!=gid:errors.append(issue('game-id-mismatch','market.normalize','Game identity does not match this matchup.',True))
    if book and row.get('book')!=book:errors.append(issue('sportsbook-mismatch','market.normalize','Offer belongs to another sportsbook.',True))
    if metric and row.get('metric')!=metric:errors.append(issue('category-mismatch','market.normalize','Offer belongs to another statistical category.',True))
    if not re.fullmatch(r'\d+',str(row.get('playerId') or '')):errors.append(issue('identity-unresolved','identity.resolve','Player identity is unverified.'))
    team=row.get('team'); feed=row.get('feedTeam')
    if team and teams and team not in teams or feed and teams and feed not in teams or team and feed and team!=feed:errors.append(issue('team-mismatch','identity.resolve','Player team conflicts with this matchup or provider team.',True))
    if row.get('playerId') and not team:errors.append(issue('team-unverified','identity.resolve','Player team is not verified.'))
    a=row.get('american');d=row.get('decimal');t=row.get('threshold')
    bad=not finite(a) or a!=int(a) or abs(a)<100 or not finite(d) or d<=1 or not finite(t) or t<=0 or t!=int(t)
    if not bad:
        expected=1+a/100 if a>0 else 1+100/abs(a)
        # MoviOdds preserves decimal prices and rounds American for display.
        if row.get('book')=='bet365':
            converted=(d-1)*100 if d>=2 else -100/(d-1);bad=abs(converted-a)>.500001
        else:bad=abs(d-expected)>1e-7
    if bad:errors.append(issue('invalid-contract-price','market.normalize','Milestone or odds are invalid/inconsistent.',True))
    stamp=epoch(row.get('checkedAt') or row.get('updatedAt'));updated=epoch(row.get('updatedAt'));tip=epoch(row.get('startsAt') or game.get('startsAt'))
    live=game.get('status')==2 or tip is not None and tip<=at;limit=120 if live else 900
    if stamp is None:errors.append(issue('price-time-unknown','market.freshness','Price capture time is unknown.'))
    elif stamp>at+120 or updated is not None and updated>at+120:errors.append(issue('future-price-time','market.freshness','Price timestamp is in the future.',True))
    elif at-stamp>limit or row.get('priceStale'):errors.append(issue('stale-price','market.freshness','Saved price is stale; reference only.'))
    if row.get('offerUnavailable'):errors.append(issue('offer-withdrawn','market.availability','Offer is suspended or no longer confirmed; it will not be restored from history.'))
    return errors

def gate_row(row, errors):
    result=copy.deepcopy(row);blocked=any(e['confirmed'] for e in errors) or any(e['code'] in ('identity-unresolved','team-unverified','price-time-unknown','stale-price','offer-withdrawn') for e in errors)
    result['dataQuality']={'version':VERSION,'status':'degraded' if any(e['confirmed'] for e in errors) else 'incomplete' if errors else 'healthy','modelBlocked':blocked,'issues':errors}
    if blocked and result.get('recommendation'):
        # Preserve a valid existing estimate for inspection; never change its number.
        result['recommendation']={**result['recommendation'],'eligible':False}
        if any(e['confirmed'] for e in errors):result['recommendation']['status']='data-invalid'
    for field in ('american','decimal','breakEven','threshold'):
        if type(result.get(field)) in (int,float) and not finite(result[field]):result[field]=None
    if result.get('recommendation') and type(result['recommendation'].get('estimatedHit')) in (int,float) and not finite(result['recommendation']['estimatedHit']):result['recommendation']['estimatedHit']=None
    return result

def validate_rows(rows,game,metric,book,at=None):
    counts=Counter(contract(r) for r in rows);result=[]
    for row in rows:
        errors=row_issues(row,game,metric=metric,book=book,at=at)
        errors += [e for e in row.get('dataQuality',{}).get('issues',[]) if e.get('confirmed') and e['code'] not in {x['code'] for x in errors}]
        if counts[contract(row)]>1:errors.append(issue('duplicate-contract','market.normalize','Duplicate contract observations require reconciliation; none is used for recommendations.',True))
        result.append(gate_row(row,errors))
    return result

def history_issues(data,player_id,season,kind):
    if data is None:return [issue('nba-history-missing','nba.history','NBA history is unavailable; offers remain visible.')]
    if not isinstance(data,dict) or not isinstance(data.get('games'),list):return [issue('nba-history-shape','nba.normalize','NBA history has an invalid schema.',True)]
    errors=[]
    if data.get('player',{}).get('id') is not None and str(data['player']['id'])!=str(player_id) or data.get('season') is not None and data['season']!=season or data.get('seasonType') is not None and data['seasonType']!=kind:errors.append(issue('nba-history-identity','nba.history','NBA history belongs to another player/season/competition.',True))
    seen=set()
    for g in data['games']:
        gid=str(g.get('id',''))
        try:datetime.strptime(g['date'],'%Y-%m-%d')
        except (ValueError,KeyError,TypeError):errors.append(issue('nba-invalid-date','nba.normalize','Invalid historical game date.',True))
        if not re.fullmatch(r'\d{10}',gid) or gid in seen:errors.append(issue('nba-game-identity','nba.normalize','Missing, inconsistent or duplicate historical game identity.',True))
        seen.add(gid)
        if any(not finite(g.get(m)) or g[m]<0 or g[m]!=int(g[m]) for m in ('PTS','REB','AST','FG3M')):errors.append(issue('nba-invalid-stat','nba.normalize','Missing or invalid historical count statistic.',True))
        elif any(m in g and g[m]!=sum(g[k] for k in keys) for m,keys in [('PRA',('PTS','REB','AST')),('PR',('PTS','REB')),('PA',('PTS','AST')),('RA',('REB','AST'))]):errors.append(issue('nba-inconsistent-combo','nba.normalize','Historical combined statistic is inconsistent.',True))
    return list({e['code']:e for e in errors}.values())

def history_for_model(data,player_id,season,kind,scope):
    errors=history_issues(data,player_id,season,kind)
    EVENTS.record(scope,'nba.history','incomplete' if errors else 'healthy',[e['code'] for e in errors])
    return None if errors else data

def raw_nba_audit(rows,player_id):
    """Check before the frozen normalizer can discard malformed appearances."""
    if not isinstance(rows,list):return False
    seen=set()
    for row in rows:
        try:
            if row.get('Player_ID',row.get('PLAYER_ID',player_id)) is not None and str(row.get('Player_ID',row.get('PLAYER_ID',player_id)))!=str(player_id):return False
            parts=str(row['MIN']).split(':');minutes=float(parts[0])+(float(parts[1])/60 if len(parts)==2 else 0)
            if not math.isfinite(minutes) or minutes<0:return False
            if minutes==0:continue  # A DNP is not missing played-game statistics.
            gid=str(row.get('Game_ID') or row.get('GAME_ID') or '')
            if not re.fullmatch(r'\d{10}',gid) or gid in seen:return False
            seen.add(gid)
            raw_date=str(row['GAME_DATE']);valid_date=False
            for fmt in ('%b %d, %Y','%Y-%m-%d','%Y-%m-%dT%H:%M:%S'):
                try:datetime.strptime(raw_date,fmt);valid_date=True;break
                except ValueError:pass
            if not valid_date or not any(v in str(row['MATCHUP']) for v in (' @ ',' vs. ')):return False
            for m in ('PTS','REB','AST','FG3M','STL','BLK','TOV'):
                x=float(row[m])
                if not math.isfinite(x) or x<0 or x!=int(x):return False
        except (ValueError,KeyError,TypeError):return False
    return True

def quarantine_nba(root, rows):
    """Only official NBA rows; never call with authenticated provider payloads."""
    import gzip
    raw=json.dumps(rows,sort_keys=True,default=str).encode();sha=hashlib.sha256(raw).hexdigest()
    if len(raw)<=2_000_000:
        folder=Path(root)/'.cache/data-quality/quarantine';folder.mkdir(parents=True,exist_ok=True);path=folder/(sha+'.json.gz')
        files=list(folder.glob('*.json.gz'));compressed=gzip.compress(raw)
        if not path.exists() and len(files)<64 and sum(p.stat().st_size for p in files)+len(compressed)<=16*1024*1024:path.write_bytes(compressed)
    return sha

def board_quality(board,at=None):
    game=board.get('game',{});rows=validate_rows(board.get('rows',[]),game,board.get('metric'),board.get('book'),at)
    problems=[e for r in rows for e in r['dataQuality']['issues']];coverage=board.get('coverage') or {}
    if board.get('status')=='error':problems.append(issue('market-load-failed','market.fetch','This market failed to load; unrelated markets continue.'))
    if board.get('status')=='loading':problems.append(issue('market-loading','market.fetch','This market scan is not finished.'))
    if not rows:problems.append(issue('market-missing','market.coverage','No offers observed; absence is not proof of a software defect.'))
    if coverage.get('status')=='partial':problems.append(issue('provider-partial','market.coverage','Provider response or normalized market is partial.'))
    if board.get('coverageAnomaly'):problems.append(issue('market-count-change','market.coverage','Player count changed; withdrawal or provider changes remain possible.'))
    for field,stage in [('forecastArchiveWarning','research.forecast-archive'),('coverageArchiveWarning','market.coverage-archive')]:
        if board.get(field):problems.append(issue('archive-failed',stage,'An archive write failed; the failure is retained in diagnostics.',True))
    for r in rows:
        model=r.get('recommendation') or {}
        if r.get('playerId') and model.get('status') not in ('ready','empty','data-invalid'):
            problems.append(issue('model-unavailable','model.inference','Player estimate is unavailable; valid sportsbook offers remain visible.'))
        if model.get('status')=='ready' and (not finite(model.get('estimatedHit')) or not 0<=model['estimatedHit']<=100 or any(k in model and model[k] is not None and not finite(model[k]) for k in ('edge','lowerHit','upperHit','conservativeROI','estimatedROI'))):
            error=issue('model-invalid-output','model.inference','Model output is invalid.',True);problems.append(error);r.update(gate_row(r,r['dataQuality']['issues']+[error]))
            for k in ('edge','lowerHit','upperHit','conservativeROI','estimatedROI'):
                if k in r['recommendation'] and not finite(r['recommendation'][k]):r['recommendation'][k]=None
    state='unavailable' if board.get('status')=='error' else 'degraded' if any(e['confirmed'] for e in problems) or board.get('coverageAnomaly') else 'incomplete' if problems else 'healthy' if coverage.get('providerCompletenessVerified') else 'unknown'
    return {**board,'rows':rows,'dataQuality':{'version':VERSION,'status':state,'issues':list({(e['stage'],e['code']):e for e in problems}.values()),'providerCompletenessVerified':bool(coverage.get('providerCompletenessVerified'))}}
