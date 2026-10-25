"""Cache-only sandbox inputs and explicit copy validation; never writes wagers."""
import copy,json,re,sqlite3,math
from datetime import datetime,timezone
from urllib.parse import urlsplit,parse_qs
from access_policy import allowed_request
from betlog import instant
from matchups import tonight_date
from points import quote_is_fresh,decimal_odds
from pregame_intelligence import blocked
from parlay_service import node_optimize


def playground_inputs(service,book,gid,strict=False):
    if book not in ('fanduel','bet365') or not re.fullmatch(r'\d{10}',str(gid)):
        raise ValueError('Choose one NBA matchup and sportsbook.')
    now=service.clock();schedule=copy.deepcopy(service.parlay.schedule() if strict else service.schedule())
    if not schedule or schedule.get('date')!=tonight_date(now):
        raise ValueError('Tonight’s schedule is unavailable; saved scenarios remain separate.')
    try:age=(now-instant(schedule['fetchedAt'])).total_seconds()
    except (ValueError,TypeError,KeyError):age=float('inf')
    schedule_current=not schedule.get('stale') and -120<=age<=360
    if strict and not schedule_current:raise ValueError('Current schedule verification is unavailable. Your actual slip is unchanged.')
    pool=service.selected_pool(schedule,book,{'lockedLegs':[]},gid)
    if len(pool['rows'])>4000:raise ValueError('Cached market set exceeds the playground limit.')
    return {**pool,'book':book,'gameId':gid,'generatedAt':now.isoformat(),'readOnly':True,'providerRequests':0 if not strict else None,'scheduleCurrent':schedule_current,'scheduleFetchedAt':schedule.get('fetchedAt')}


def verify_scenario(service,data,engine=node_optimize):
    if not isinstance(data,dict) or set(data)!={'book','gameId','legs'}:raise ValueError('Send the exact scenario selections.')
    legs=data['legs']
    if not isinstance(legs,list) or not 1<=len(legs)<=8:raise ValueError('Copy one to eight milestones.')
    pool=playground_inputs(service,data['book'],data['gameId'],strict=True);now=service.clock()
    mapping={(str(r.get('playerId')),r.get('metric'),r.get('threshold')):r for r in pool['rows']}
    current=[];seen=set()
    for leg in legs:
        if not isinstance(leg,dict):raise ValueError('Invalid selection.')
        if leg.get('book')!=data['book'] or leg.get('gameId')!=data['gameId']:raise ValueError('An SGP cannot mix games or sportsbooks.')
        if not re.fullmatch(r'\d{1,8}',str(leg.get('playerId',''))) or leg.get('metric') not in ('PTS','REB','AST','FG3M') or type(leg.get('threshold')) is not int or not 0<leg['threshold']<=200:raise ValueError('Invalid milestone identity.')
        group=(str(leg['playerId']),leg['metric'])
        if group in seen:raise ValueError('One target per player and statistic.')
        seen.add(group);row=mapping.get((*group,leg['threshold']))
        if not row or row.get('offerUnavailable') or row.get('priceStale') or not quote_is_fresh(row.get('checkedAt') or row.get('updatedAt'),now):raise ValueError('A contract is withdrawn, missing or stale. Review updated cached markets before copying.')
        if any(row.get(k)!=leg.get(k) for k in ('id','book','gameId','playerId','metric','threshold','american','decimal','startsAt')):raise ValueError('Market prices or contract details changed. Review the scenario before copying.')
        decimal=decimal_odds(row.get('american'))
        if data['book']=='bet365' and row.get('decimal') is not None:
            d=row['decimal']
            if isinstance(d,bool) or not isinstance(d,(int,float)) or not math.isfinite(d) or d<=1:raise ValueError('Invalid decimal odds.')
            american=(d-1)*100 if d>=2 else -100/(d-1)
            if abs(american-row['american'])>.500001:raise ValueError('Decimal and American odds disagree.')
        if row.get('dataQuality',{}).get('modelBlocked') and any(i.get('confirmed') for i in row.get('dataQuality',{}).get('issues',[])):raise ValueError('This market has a confirmed data-quality problem.')
        if blocked(row,now):raise ValueError('A player is confirmed unavailable. Review this selection.')
        current.append(copy.deepcopy(row))
    assessment=engine({'operation':'compatibility','legs':current,'book':data['book'],'evidence':pool['evidence'],'now':now.timestamp()*1000,'maxRuntimeMs':1000},service.parlay.node())
    if not isinstance(assessment,dict) or type(assessment.get('blocked')) is not bool or 'status' not in assessment:raise ValueError('Compatibility could not be verified.')
    if assessment.get('blocked') or assessment.get('conflictingObservations'):raise ValueError('Compatibility is blocked or conflicting; review this exact ticket.')
    # Re-read cached schedule/markets after the bounded compatibility check.
    after=playground_inputs(service,data['book'],data['gameId'],strict=True)
    if after['fingerprint']!=pool['fingerprint'] or after['marketSnapshot']!=pool['marketSnapshot']:raise ValueError('Markets changed during validation. Review and copy again.')
    return {'legs':current,'gameId':data['gameId'],'book':data['book'],'checkedAt':service.clock().isoformat(),'compatibility':assessment,'databaseWrites':0}


def attach_playground(base):
    class PlaygroundHandler(base):
        def do_GET(self):
            u=urlsplit(self.path)
            if u.path!='/api/playground':return super().do_GET()
            if not allowed_request(self.headers.get('Host','')):return self.send_json({'error':'Open the private Courtside app'},403)
            try:
                q=parse_qs(u.query);return self.send_json(playground_inputs(self.automatic,q.get('book',['fanduel'])[0],q.get('game',[''])[0]))
            except (ValueError,KeyError,TypeError) as e:return self.send_json({'error':str(e)},422)
            except (OSError,RuntimeError,sqlite3.Error):return self.send_json({'error':'Cached markets are unavailable; your slip is unchanged.'},503)
        def do_POST(self):
            if urlsplit(self.path).path!='/api/playground/verify':return super().do_POST()
            if not allowed_request(self.headers.get('Host',''),self.headers.get('Origin'),mutation=True):return self.send_json({'error':'Use the private Courtside app'},403)
            if self.headers.get('Content-Type','').split(';')[0].strip()!='application/json':return self.send_json({'error':'Send JSON selections'},415)
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=262144:raise ValueError('Scenario request is empty or too large.')
                return self.send_json(verify_scenario(self.automatic,json.loads(self.rfile.read(n))))
            except (ValueError,KeyError,TypeError) as e:return self.send_json({'error':str(e)},422)
            except (OSError,RuntimeError,sqlite3.Error):return self.send_json({'error':'Validation is unavailable. Your slip is unchanged.'},503)
    return PlaygroundHandler
