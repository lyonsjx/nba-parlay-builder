"""NBA history and settlement, FanDuel prices, and supplemental live totals."""
from http.server import ThreadingHTTPServer
from access_policy import allowed_request
from web_assets import AppAssetHandler
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from datetime import datetime, timezone
import argparse
import json
import os
import re
import threading
import time
import math
import signal

from nba_api.stats.endpoints import playergamelog, scoreboardv3, commonteamroster, boxscoresummaryv3, boxscoretraditionalv3
from nba_api.stats.static import players, teams
from analytics import METRICS, normalize, analyze
from matchups import tonight_date, normalize_scoreboard, normalize_roster
from points_feed import get_board, peek_board, fanduel_source
from points import PROP_CATEGORIES, BOOKS, categories_for_book
from betlog import BetStore, BetChecker, normalize_final_box
from duplicate_bets import GuardedJournalStore as JournalStore,DuplicateBet
from exact_shadow import ExactShadow
from sgp_feedback import CompatibilityStore
from sgp_pricing_intelligence import quick_quote, safe_context, collect as pricing_inputs, report as pricing_report
from model_health import ModelHealth
from shadow_diagnostics import diagnostic_csv
from live_stats import LiveStats
from shadow_models import auxiliary
from role_detection import auxiliary as role_auxiliary
from data_quality import EVENTS,raw_nba_audit,quarantine_nba
from shadow_service import ShadowService

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / '.cache' / 'nba'
CACHE.mkdir(parents=True, exist_ok=True)
PLAYER_LIST = players.get_players()
PLAYER_MAP = {str(p['id']):p for p in PLAYER_LIST}
TEAM_LIST = teams.get_teams()
TEAM_ABBRS = {t['abbreviation'] for t in TEAM_LIST}
LOCKS = {}
LOCK_GUARD = threading.Lock()
# The library uses a shared requests session. Serialize NBA calls, while keeping
# cached responses and static files responsive in the threaded local server.
UPSTREAM_LOCK = threading.Lock()
TIMEOUT = float(os.getenv('NBA_API_TIMEOUT', '15'))
SCHEDULE_REFRESHING=set()
SCHEDULE_RETRY_AT={}
SCHEDULE_ERRORS=set()
NBA_HISTORY_RETRY_AT={}
BET_STORE = JournalStore(os.getenv('COURTSIDE_BET_DB', str(ROOT/'data'/'bets.sqlite3')))
LIVE_STATS = LiveStats(ROOT / '.cache' / 'live')


def fetch_bet_game(game_id, refresh=False):
    def load():
        summary = boxscoresummaryv3.BoxScoreSummaryV3(game_id=game_id,timeout=TIMEOUT).get_dict()
        game = summary.get('boxScoreSummary') or {}
        if str(game.get('gameId')) != game_id:
            raise ValueError('NBA returned another game.')
        traditional = None
        if game.get('gameStatus') == 3:
            traditional = boxscoretraditionalv3.BoxScoreTraditionalV3(game_id=game_id,timeout=TIMEOUT).get_dict()
        return normalize_final_box(summary,traditional)
    return fetch_matchup_data('bet_result_'+game_id,60 if refresh else 180,load)


BET_CHECKER = BetChecker(BET_STORE,fetch_bet_game)


def fetch_matchup_data(key, ttl, load):
    path = CACHE / f'{key}.json'
    with LOCK_GUARD:
        lock = LOCKS.setdefault(key, threading.Lock())
    with lock:
        saved = None
        try:
            saved = json.loads(path.read_text())
        except (OSError, ValueError):
            pass
        if saved and time.time() - saved['cachedAt'] < ttl:
            return {**saved, 'cached':True}
        try:
            with UPSTREAM_LOCK:
                result = load()
            result.update(source='nba_api / NBA Stats', fetchedAt=datetime.now(timezone.utc).isoformat(), cachedAt=time.time())
            temporary = path.with_suffix('.tmp')
            temporary.write_text(json.dumps(result, allow_nan=False))
            temporary.replace(path)
            return {**result, 'cached':False}
        except Exception as error:
            if saved:
                return {**saved, 'cached':True, 'stale':True}
            raise RuntimeError('NBA Stats could not load the matchup data. Retry shortly; player research is still available.') from error


def fetch_tonight():
    day = tonight_date()
    key='schedule_' + day
    def load():
        payload = scoreboardv3.ScoreboardV3(game_date=day, timeout=TIMEOUT).get_dict()
        return {'date':day, 'season':current_season(), 'timezone':'America/Toronto', 'games':normalize_scoreboard(payload, day)}
    # Date-specific keys prevent yesterday's slate from appearing as tonight.
    saved=None
    try:
        saved=json.loads((CACHE/f'{key}.json').read_text())
        if saved.get('date')!=day:saved=None
    except (OSError,ValueError):pass
    if saved:
        age=time.time()-saved['cachedAt']
        if age>=300:
            def refresh():
                try:
                    result=fetch_matchup_data(key,300,load)
                    with LOCK_GUARD:
                        if result.get('stale'):SCHEDULE_ERRORS.add(day)
                        else:SCHEDULE_ERRORS.discard(day)
                        SCHEDULE_RETRY_AT[day]=time.time()+60
                finally:
                    with LOCK_GUARD:SCHEDULE_REFRESHING.discard(day)
            with LOCK_GUARD:
                if day not in SCHEDULE_REFRESHING and time.time()>=SCHEDULE_RETRY_AT.get(day,0):
                    SCHEDULE_REFRESHING.add(day)
                    threading.Thread(target=refresh,daemon=True).start()
                failed=day in SCHEDULE_ERRORS
            return {**saved,'cached':True,**({'stale':True} if failed else {}),'refreshing':True}
        return {**saved,'cached':True}
    return fetch_matchup_data(key,300,load)


def fetch_game_roster(game_id):
    schedule = fetch_tonight()
    game = next((game for game in schedule['games'] if game['id'] == game_id), None)
    if game is None:
        raise ValueError('Choose a game from tonight’s NBA schedule.')
    season = schedule['season']
    sides = []
    for side in ('away', 'home'):
        team = game[side]
        def load(team=team):
            payload = commonteamroster.CommonTeamRoster(team_id=team['id'], season=season, league_id_nullable='00', timeout=TIMEOUT).get_normalized_dict()
            if 'CommonTeamRoster' not in payload:
                raise ValueError('NBA roster returned an unexpected format.')
            return {'players':normalize_roster(payload['CommonTeamRoster']), 'season':season}
        try:
            data = fetch_matchup_data(f'roster_{team["id"]}_{season}', 3600, load)
            # New rookies may not yet exist in the package's static directory.
            with LOCK_GUARD:
                for member in data['players']:
                    if member['id'] not in PLAYER_MAP:
                        entry = {'id':int(member['id']), 'full_name':member['name'], 'first_name':member['name'].split(' ')[0], 'last_name':member['name'].split(' ')[-1], 'is_active':True}
                        PLAYER_MAP[member['id']] = entry
                        PLAYER_LIST.append(entry)
            sides.append({'side':side, 'team':team, **data})
        except RuntimeError as error:
            sides.append({'side':side, 'team':team, 'players':[], 'error':str(error)})
    return {'game':game, 'date':schedule['date'], 'season':season, 'teams':sides, 'source':'nba_api / NBA Stats', 'scheduleStale':bool(schedule.get('stale'))}


def fetch_log(player_id, season, kind, refresh=False):
    cache_key = f'{player_id}_{season}_{kind.replace(" ","_")}'
    path = CACHE / f'{cache_key}.json'
    with LOCK_GUARD:
        lock = LOCKS.setdefault(cache_key, threading.Lock())
    with lock:
        saved = None
        try:
            saved = json.loads(path.read_text())
        except (OSError, ValueError):
            pass
        # Empty current-season responses get short TTLs too. A manual retry has
        # a one-minute cooldown so clicking cannot hammer the upstream service.
        age = time.time() - saved['cachedAt'] if saved else math.inf
        ttl = 900 if season == current_season() else 86400
        if saved and age < (60 if refresh else ttl):
            return {**saved, 'cached':True}
        if time.time()<NBA_HISTORY_RETRY_AT.get(cache_key,0):
            if saved:return {**saved,'cached':True,'stale':True,'warning':'NBA history refresh is in a bounded cooldown.'}
            raise RuntimeError('NBA history is temporarily unavailable; automatic retry is bounded.')
        try:
            with UPSTREAM_LOCK:
                response = playergamelog.PlayerGameLog(player_id=int(player_id), season=season, season_type_all_star=kind, timeout=TIMEOUT)
                data = response.get_normalized_dict()
            if 'PlayerGameLog' not in data:
                raise ValueError('Unexpected NBA response')
            if not raw_nba_audit(data['PlayerGameLog'],player_id):
                source_hash=quarantine_nba(ROOT,data['PlayerGameLog'])
                EVENTS.record(cache_key,'nba.normalize','degraded',['invalid-nba-response'],sourceHash=source_hash)
                raise ValueError('Invalid NBA appearance data')
            result = {'player':PLAYER_MAP[player_id], 'season':season, 'seasonType':kind, 'source':'nba_api / NBA Stats', 'fetchedAt':datetime.now(timezone.utc).isoformat(), 'cachedAt':time.time(), 'games':normalize(data['PlayerGameLog']), 'auxiliary':auxiliary(data['PlayerGameLog']), 'roleAuxiliary':role_auxiliary(data['PlayerGameLog'])}
            temp = path.with_suffix('.tmp')
            temp.write_text(json.dumps(result, allow_nan=False))
            temp.replace(path)
            NBA_HISTORY_RETRY_AT.pop(cache_key,None)
            EVENTS.record(cache_key,'nba.fetch','healthy')
            return {**result, 'cached':False}
        except Exception as error:
            NBA_HISTORY_RETRY_AT[cache_key]=time.time()+60
            EVENTS.record(cache_key,'nba.fetch','incomplete',['nba-refresh-failed'],exceptionType=type(error).__name__)
            if saved:
                return {**saved, 'cached':True, 'stale':True, 'warning':'NBA Stats could not be reached. Showing the saved snapshot; check its fetch time.'}
            raise RuntimeError('NBA Stats did not return a game log. Retry shortly. No fallback provider or generated statistics are used.') from error


def current_season():
    from zoneinfo import ZoneInfo
    now = datetime.now(ZoneInfo('America/Toronto'))
    year = now.year if now.month >= 10 else now.year-1
    return f'{year}-{str(year+1)[-2:]}'


def read_shadow_log(player_id,season,kind):
    """Read exactly the existing NBA cache; no shadow-specific upstream requests."""
    if not player_id or not season or not kind:return None
    path=CACHE/f'{player_id}_{season}_{kind.replace(" ","_")}.json'
    try:return json.loads(path.read_text())
    except (OSError,ValueError):return None

COMPATIBILITY=CompatibilityStore(os.getenv('COURTSIDE_COMPATIBILITY_DB',str(ROOT/'data'/'sgp_compatibility.sqlite3')))

EXACT_SHADOW=None
EXACT_SHADOW_ERROR=None
try:EXACT_SHADOW=ExactShadow(os.getenv('COURTSIDE_EXACT_SHADOW_DB',str(ROOT/'data'/'exact_shadow.sqlite3')),read_shadow_log,fetch_bet_game)
except Exception as error:EXACT_SHADOW_ERROR=str(error)


SHADOW=None
SHADOW_ERROR=None
try:
    SHADOW=ShadowService(os.getenv('COURTSIDE_SHADOW_DB',str(ROOT/'data'/'shadow_forecasts.sqlite3')),
                         fetch_tonight,read_shadow_log,fetch_bet_game,BET_STORE)
except Exception as error:
    SHADOW_ERROR=str(error)

RESEARCH=None
RESEARCH_ERROR=None
try:
    if SHADOW:
        from research_state import ResearchState
        from research_markets import MarketScanner
        from research_pipeline import ResearchPipeline
        from research_scheduler import ResearchScheduler
        RESEARCH=ResearchScheduler(ResearchState(SHADOW.store),ResearchPipeline(None,SHADOW,fetch_tonight,MarketScanner(fetch_game_roster,fetch_log)))
        RESEARCH.pipeline.state=RESEARCH.state
except Exception as error:RESEARCH_ERROR=str(error)

# Interactive discovery/search is isolated from the versioned automated cohort.
from parlay_service import ParlayService,shared_board_loader
def interactive_priors(day,book):
    prior={}
    if RESEARCH:
        with RESEARCH.state.store.connect() as db:
            from market_snapshot_reader import research_boards
            saved=research_boards(db,day,book)
        for record in saved:
            detail=json.loads(record[0]);board=detail.get('board')
            if board:
                board['upstreamOfferedContracts']=detail.get('rows',len(board.get('rows',[])))
                prior.setdefault((detail['gameId'],detail['metric']),[]).append(board)
    # UI board jobs may contain a newer suspension than the durable research scan.
    from points_feed import JOBS,JOBS_LOCK,snapshot
    with JOBS_LOCK:
        for b in JOBS.values():
            if b.get('date')==day and b.get('book')==book:
                prior.setdefault((b['game']['id'],b['metric']),[]).append(snapshot(b))
    return prior
def interactive_node():
    import shutil
    node=RESEARCH.state.settings()['config']['nodePath'] if RESEARCH else shutil.which('node')
    if not node or not Path(node).is_file():raise RuntimeError('Interactive Node runtime is unavailable')
    return node
PARLAY=ParlayService(fetch_tonight,shared_board_loader(fetch_game_roster,fetch_log),interactive_priors,interactive_node,evidence_loader=COMPATIBILITY.list,on_ready=lambda job:EXACT_SHADOW.capture(job) if EXACT_SHADOW else {'status':'unavailable','error':EXACT_SHADOW_ERROR})


MODEL_HEALTH=None
MODEL_HEALTH_ERROR=None
try:
    if RESEARCH:
        from points_feed import FORECAST_STORE
        MODEL_HEALTH=ModelHealth(FORECAST_STORE.path,SHADOW.store.path,COMPATIBILITY.path,BET_STORE.path,root=ROOT,result_loader=fetch_bet_game)
        MODEL_HEALTH.scheduler_status=lambda:{'status':RESEARCH.health['status'],'activeJob':RESEARCH.active_id,'nextWindow':RESEARCH.health.get('nextWindow'),'leaseOwned':RESEARCH.state.owns(RESEARCH.owner),'error':RESEARCH.health.get('error')}
        RESEARCH.maintenance=MODEL_HEALTH
except Exception as error:MODEL_HEALTH_ERROR=str(error)


class Handler(AppAssetHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT/'web'), **kwargs)

    def log_message(self, fmt, *args):
        # Request query strings contain no credentials; logs are local only.
        print(f'{self.address_string()} {fmt % args}', flush=True)

    def send_json(self, payload, status=200):
        data=json.dumps(payload,allow_nan=False).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('X-Content-Type-Options','nosniff')
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        path = urlsplit(self.path).path
        if not path.startswith(('/api/bets','/api/shadow/','/api/parlay/')):
            return self.send_json({'error':'Not found'},404)
        host = self.headers.get('Host','')
        origin = self.headers.get('Origin')
        if not allowed_request(host, origin, mutation=True):
            return self.send_json({'error':'Bet log changes must come from this local app.'},403)
        if self.headers.get('Content-Type','').split(';')[0].strip() != 'application/json':
            return self.send_json({'error':'Send JSON ticket data.'},415)
        try:
            length = int(self.headers.get('Content-Length','0'))
            if not 0 < length <= (2097152 if path.startswith('/api/shadow/') else 65536):
                raise ValueError('Ticket request is empty or too large.')
            data = json.loads(self.rfile.read(length))
            if not isinstance(data,dict):
                raise ValueError('Send a JSON object.')
            if path.startswith('/api/parlay/'):
                try:
                    if path=='/api/parlay/quote':
                        return self.send_json(quick_quote(data,COMPATIBILITY,PARLAY,clock=COMPATIBILITY.clock),201)
                    if path=='/api/parlay/feedback':
                        ticket,settings=PARLAY.generated(data.get('jobId'),data.get('ticketId'))
                        record=COMPATIBILITY.record(data,ticket['legs'],settings)
                        safe_context(COMPATIBILITY,record,ticket)
                        return self.send_json({'observation':record,'evidence':COMPATIBILITY.list(record['book'],record['gameId'])},201)
                    if path=='/api/parlay/optimize':return self.send_json(PARLAY.submit(data),202)
                    if path not in ('/api/parlay/verify','/api/parlay/cancel') or set(data)-({'jobId','ticketId'} if path.endswith('verify') else {'jobId'}):raise ValueError('Invalid interactive request')
                    if not re.fullmatch(r'[0-9a-f-]{36}',str(data.get('jobId',''))):raise ValueError('Invalid interactive job identity')
                    if path.endswith('cancel'):return self.send_json(PARLAY.cancel(data['jobId']))
                    if not isinstance(data.get('ticketId'),str) or len(data['ticketId'])>8192:raise ValueError('Invalid ticket identity')
                    return self.send_json(PARLAY.verify(data['jobId'],data['ticketId']))
                except BlockingIOError as error:return self.send_json({'error':str(error)},429)
                except KeyError:return self.send_json({'error':'Interactive job expired; generate again'},404)
                except RuntimeError as error:return self.send_json({'error':str(error)},503)
            if path.startswith('/api/shadow/'):
                if SHADOW is None:return self.send_json({'error':'Research archive unavailable: '+str(SHADOW_ERROR)},503)
                try:
                    if path=='/api/shadow/research/config':
                        if RESEARCH is None:raise RuntimeError('Automated research unavailable: '+str(RESEARCH_ERROR))
                        if data.get('enabled') is False and not data.get('config'):
                            with RESEARCH.state.store.connect() as db:db.execute('UPDATE research_control SET enabled=0 WHERE id=1')
                            RESEARCH.state.event('disabled',{});return self.send_json(RESEARCH.state.settings())
                        return self.send_json(RESEARCH.verify(data.get('config'),data.get('enabled')))
                    if path=='/api/shadow/research/run':
                        if RESEARCH is None:raise RuntimeError('Automated research unavailable: '+str(RESEARCH_ERROR))
                        return self.send_json({'queued':RESEARCH.manual()},202)
                    if path=='/api/shadow/context':return self.send_json(SHADOW.context(data),201)
                    if path=='/api/shadow/archive':return self.send_json(SHADOW.archive(data),201)
                    if path=='/api/shadow/quote':return self.send_json(SHADOW.store.quote(data),201)
                    return self.send_json({'error':'Not found'},404)
                except (ValueError,TypeError,OverflowError):raise
                except Exception as error:return self.send_json({'error':'Research data could not be saved: '+str(error)},503)
            if path=='/api/bets/import':
                ticket=BET_STORE.import_historical(data)
                BET_CHECKER.kick()
                return self.send_json({'bet':ticket},201)
            if path=='/api/bets':
                ticket = BET_STORE.create(data)
                BET_CHECKER.kick()
                return self.send_json({'bet':ticket},201)
            if path=='/api/bets/check':
                BET_CHECKER.kick(force=True)
                return self.send_json({'check':BET_CHECKER.status()},202)
            if path=='/api/bets/reconcile':
                return self.send_json(BET_STORE.reconcile_many(data))
            match = re.fullmatch(r'/api/bets/([0-9a-f-]{36})/(archive|settlement)',path)
            if not match:
                return self.send_json({'error':'Not found'},404)
            bet_id, action = match.groups()
            if action=='archive':
                if not isinstance(data.get('archived'),bool):
                    raise ValueError('Choose archive or restore.')
                BET_STORE.archive(bet_id,data['archived'])
            else:
                BET_STORE.settle_manually(bet_id,data)
                if data.get('status')=='auto':
                    BET_CHECKER.kick(force=True)
            return self.send_json({'ok':True})
        except DuplicateBet as error:
            return self.send_json({'error':str(error),'code':'DUPLICATE_BET','duplicates':error.bets},409)
        except (ValueError,TypeError,OverflowError) as error:
            return self.send_json({'error':str(error)},400)

    def do_GET(self):
        url=urlsplit(self.path)
        if url.path == '/api/version':
            return AppAssetHandler.do_GET(self)
        if not url.path.startswith('/api/'):
            return super().do_GET()
        q=parse_qs(url.query)
        def one(key, default=''):
            return q.get(key,[default])[0]
        if url.path.startswith('/api/parlay/jobs/'):
            if not allowed_request(self.headers.get('Host','')):return self.send_json({'error':'Open optimization from the private app'},403)
            job_id=url.path.rsplit('/',1)[-1]
            if not re.fullmatch(r'[0-9a-f-]{36}',job_id):return self.send_json({'error':'Invalid interactive job identity'},400)
            try:return self.send_json(PARLAY.get(job_id))
            except KeyError:return self.send_json({'error':'Interactive job expired; generate again'},404)
        if url.path in ('/api/shadow/report','/api/shadow/config','/api/shadow/diagnostics.csv','/api/shadow/research'):
            if not allowed_request(self.headers.get('Host','')):
                return self.send_json({'error':'Open research from the local app'},403)
            if SHADOW is None:return self.send_json({'error':'Research archive unavailable: '+str(SHADOW_ERROR)},503)
            try:
                if url.path=='/api/shadow/research':return self.send_json(RESEARCH.report() if RESEARCH else {'status':'unavailable','error':RESEARCH_ERROR})
                if url.path.endswith('/diagnostics.csv'):
                    content=diagnostic_csv(SHADOW.store.records()).encode()
                    self.send_response(200)
                    self.send_header('Content-Type','text/csv; charset=utf-8')
                    self.send_header('Content-Disposition','attachment; filename="courtside-shadow-diagnostics.csv"')
                    self.send_header('Cache-Control','no-store')
                    self.send_header('Content-Length',str(len(content)))
                    self.end_headers();self.wfile.write(content);return
                return self.send_json({**SHADOW.report(),'exactOptimizer':EXACT_SHADOW.report() if EXACT_SHADOW else None,'exactOptimizerError':EXACT_SHADOW_ERROR,'automatedResearch':RESEARCH.report() if RESEARCH and RESEARCH.pipeline.shadow is SHADOW else None} if url.path.endswith('/report') else {'sampleLimit':SHADOW.store.controls.sample,'controls':SHADOW.store.controls.json()})
            except Exception as error:return self.send_json({'error':'Research report unavailable: '+str(error)},503)
        if url.path == '/api/parlay/pricing-intelligence':
            if not allowed_request(self.headers.get('Host','')):return self.send_json({'error':'Open pricing research from Courtside'},403)
            try:
                return self.send_json(pricing_report(pricing_inputs(COMPATIBILITY.path,BET_STORE.path,ROOT/'data/shadow_forecasts.sqlite3',ROOT/'data/exact_shadow.sqlite3',forecast_limit=100)))
            except (ValueError,RuntimeError,OSError) as error:return self.send_json({'error':'Pricing research unavailable; source records are preserved.'},503)
        if url.path == '/api/parlay/compatibility':
            if not allowed_request(self.headers.get('Host','')):return self.send_json({'error':'Open feedback from Courtside'},403)
            if one('book') not in BOOKS or not re.fullmatch(r'\d{10}',one('game')):return self.send_json({'error':'Choose a sportsbook and game'},400)
            return self.send_json({'evidence':COMPATIBILITY.list(one('book'),one('game')),'patterns':COMPATIBILITY.patterns()})
        if url.path == '/api/players':
            return self.send_json({'players':PLAYER_LIST,'teams':TEAM_LIST,'propCategories':[{'metric':metric,**category} for metric,category in PROP_CATEGORIES.items()],'sportsbooks':[{'key':book,**info,'source':fanduel_source() if book=='fanduel' else info['source'],'categories':[{'metric':metric,**category} for metric,category in categories_for_book(book).items()]} for book,info in BOOKS.items()],'currentSeason':current_season(),'source':'nba_api static player directory'})
        if url.path == '/api/model-health/report':
            if not allowed_request(self.headers.get('Host','')):return self.send_json({'error':'Open model health from the private app.'},403)
            if not MODEL_HEALTH:return self.send_json({'error':'Model health unavailable'},503)
            from model_registry import connection
            with connection(MODEL_HEALTH.store.path) as db:record=db.execute('SELECT path FROM mh_report_runs WHERE period=?',(one('period'),)).fetchone()
            if not record:return self.send_json({'error':'Recorded report not found'},404)
            report_path=(ROOT/record[0]).resolve()
            if not report_path.is_relative_to((ROOT/'reports/model-health').resolve()):return self.send_json({'error':'Invalid report path'},400)
            try:return self.send_json(json.loads(report_path.read_text()))
            except (OSError,ValueError):return self.send_json({'error':'Recorded report unavailable; inspect monitoring events'},503)
        if url.path == '/api/model-health':
            if not allowed_request(self.headers.get('Host','')):return self.send_json({'error':'Open model health from the private app.'},403)
            if MODEL_HEALTH:return self.send_json(MODEL_HEALTH.cached())
            return self.send_json({'error':MODEL_HEALTH_ERROR or 'Research service unavailable'},503)
        if url.path == '/api/health':
            return self.send_json({'ok':True,'source':'nba_api','season':current_season()})
        if url.path == '/api/bets':
            if not allowed_request(self.headers.get('Host','')):
                return self.send_json({'error':'Open the bet log from the local app.'},403)
            return self.send_json({'bets':BET_STORE.list(),'check':BET_CHECKER.status()})
        if url.path == '/api/live-game':
            try:
                if not re.fullmatch(r'\d{10}', one('game')):
                    raise ValueError('Choose a valid NBA game.')
                roster = fetch_game_roster(one('game'))
                return self.send_json(LIVE_STATS.get(roster['game'], roster, one('refresh') == '1'))
            except ValueError as error:
                return self.send_json({'error':str(error)},400)
            except RuntimeError as error:
                return self.send_json({'error':str(error)},503)
        if url.path in ('/api/tonight', '/api/game-roster'):
            try:
                data = fetch_tonight() if url.path == '/api/tonight' else fetch_game_roster(one('game'))
                return self.send_json(data)
            except ValueError as error:
                return self.send_json({'error':str(error)},400)
            except RuntimeError as error:
                return self.send_json({'error':str(error)},503)
        if url.path in ('/api/points-board','/api/prop-board'):
            try:
                season=one('season','2025-26');kind=one('type','Regular Season');metric=one('metric','PTS');book=one('book','fanduel')
                if book not in BOOKS:raise ValueError('Choose FanDuel or bet365.')
                if not re.fullmatch(r'20[0-9]{2}-[0-9]{2}',season) or int(season[-2:]) != (int(season[:4])+1)%100 or season>current_season():raise ValueError('Choose a valid history season.')
                if kind not in ('Regular Season','Playoffs'):raise ValueError('Choose regular season or playoffs.')
                if metric not in PROP_CATEGORIES:raise ValueError('Choose a supported stat category.')
                if one('refresh')!='1':
                    existing=peek_board(one('game'),tonight_date(),season,kind,metric,book)
                    if existing is not None:return self.send_json(existing)
                schedule=fetch_tonight()
                game=next((game for game in schedule['games'] if game['id']==one('game')),None)
                if game is None:raise ValueError('Choose a game from tonight’s NBA schedule.')
                return self.send_json(get_board(game,schedule['date'],season,kind,fetch_game_roster,fetch_log,one('priority'),one('refresh')=='1',metric,book))
            except ValueError as error:
                return self.send_json({'error':str(error)},400)
            except RuntimeError as error:
                return self.send_json({'error':str(error)},503)
        if url.path != '/api/analyze':
            return self.send_json({'error':'Not found'},404)
        try:
            player_id=one('player','1630567')
            season=one('season','2025-26')
            kind=one('type','Regular Season')
            metric=one('metric','PTS')
            venue=one('venue','all')
            opponent=one('opponent')
            comparison_opponent=one('compareOpponent')
            window=int(one('window','10'))
            line_text=one('line')
            line=float(line_text) if line_text else None
            if player_id not in PLAYER_MAP: raise ValueError('Choose a player from the directory.')
            if not re.fullmatch(r'20[0-9]{2}-[0-9]{2}',season) or int(season[-2:]) != (int(season[:4])+1)%100 or season>current_season(): raise ValueError('Choose a valid season.')
            if kind not in ('Regular Season','Playoffs'):raise ValueError('Choose regular season or playoffs.')
            if metric not in METRICS:raise ValueError('Unknown prop statistic.')
            if venue not in ('all','home','away'):raise ValueError('Unknown venue.')
            if opponent and opponent not in TEAM_ABBRS:raise ValueError('Unknown opponent.')
            if comparison_opponent and comparison_opponent not in TEAM_ABBRS:raise ValueError('Unknown matchup opponent.')
            if window not in (0,5,10,20):raise ValueError('Choose 5, 10, 20 or all games.')
            if line is not None and (not math.isfinite(line) or line<0 or line>1000):raise ValueError('Enter a prop line from 0 to 1000.')
            data=fetch_log(player_id,season,kind,one('refresh')=='1')
            report=analyze(data['games'],metric,line,venue,opponent,window,comparison_opponent)
            return self.send_json({**data,**report})
        except ValueError as error:
            return self.send_json({'error':str(error)},400)
        except RuntimeError as error:
            return self.send_json({'error':str(error)},503)
        except (BrokenPipeError,ConnectionResetError):
            pass


# Additive advisor adapter; existing handlers and model/scheduler wiring are unchanged.
from advisor_http import attach_advisor
Handler.settlement_checkers=[BET_CHECKER,*([SHADOW.settler] if SHADOW else []),*([EXACT_SHADOW.settler] if EXACT_SHADOW else [])]
Handler=attach_advisor(Handler,PARLAY,ROOT,RESEARCH)
from insights_http import attach_insights
Handler=attach_insights(Handler,ROOT,MODEL_HEALTH,RESEARCH)
from pregame_http import attach_pregame
Handler=attach_pregame(Handler,ROOT,PARLAY,RESEARCH,fetch_game_roster,read_shadow_log)
from quality_http import attach_quality
Handler=attach_quality(Handler,ROOT,PARLAY,RESEARCH)
from adaptive_pricing_http import attach_pricing
Handler=attach_pricing(Handler,ROOT,RESEARCH)
from game_lab_http import attach_game_lab
Handler=attach_game_lab(Handler,ROOT)
from live_tracker_http import attach_live_tracker
Handler=attach_live_tracker(Handler,ROOT,BET_STORE.list,LIVE_STATS)
from player_explorer_http import attach_player_explorer
Handler=attach_player_explorer(Handler,ROOT,PLAYER_LIST)
from playground_http import attach_playground
Handler=attach_playground(Handler)
from courtside_replay_http import attach_replay
Handler=attach_replay(Handler,ROOT,BET_STORE.list)
from timing_http import attach_timing
Handler=attach_timing(Handler,ROOT)
from workflow_http import attach_workflows
Handler=attach_workflows(Handler)

if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8766)
    args=parser.parse_args()
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    BET_CHECKER.start()
    if EXACT_SHADOW:EXACT_SHADOW.settler.start()
    if SHADOW:SHADOW.settler.start()
    else:print('Shadow research unavailable: '+str(SHADOW_ERROR),flush=True)
    if RESEARCH:RESEARCH.start()
    else:print('Automated research unavailable: '+str(RESEARCH_ERROR),flush=True)
    Handler.quality.start()
    Handler.live_tracker.start()
    print(f'Courtside NBA Prop Lab: http://127.0.0.1:{args.port}',flush=True)
    def stop_backend(*_):raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,stop_backend)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        if getattr(Handler,'automatic',None):Handler.automatic.selection=None
        if getattr(Handler,'automatic_executor',None):Handler.automatic_executor.shutdown(wait=False,cancel_futures=True)
        Handler.live_tracker.stop()
        Handler.quality.stop()
        if RESEARCH:RESEARCH.stop()
        if SHADOW:SHADOW.settler.stop_event.set()
        if EXACT_SHADOW:EXACT_SHADOW.settler.stop_event.set()
        server.server_close()
