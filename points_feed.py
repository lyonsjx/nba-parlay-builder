"""Server-only odds credentials, cached FanDuel feed, progressive board jobs."""
from pathlib import Path
from datetime import datetime, timezone
import copy
import json
import os
import threading
import time
import requests
import sqlite3
from nba_api.stats.static import teams as nba_teams
from points import PROP_CATEGORIES, BOOKS, milestone_allowed, normalize_milestones, match_players, screen_milestone, canonical_name, quote_is_fresh
from recommendations import model_context, assess_leg
from player_identity import match_players,IDENTITY_VERSION
import moviodds_feed
import fanline_feed
from forecast_log import ForecastStore
from market_coverage import CoverageStore,board_coverage,stored_profiles,epoch as coverage_epoch
from data_quality import EVENTS,validate_rows,board_quality,history_for_model
from market_player_history import recent_performances

ROOT=Path(__file__).resolve().parent
CACHE=ROOT/'.cache'/'fanduel'
CACHE.mkdir(parents=True,exist_ok=True)
TEAM_MAP={canonical_name(team['full_name']):team['abbreviation'] for team in nba_teams.get_teams()}
TEAM_MAP[canonical_name('LA Clippers')]='LAC'
JOBS={}
JOBS_LOCK=threading.Lock()
FEED_LOCK=threading.Lock()
FORECAST_STORE=ForecastStore(os.getenv('COURTSIDE_FORECAST_DB',str(ROOT/'data'/'forecasts.sqlite3')))

class OddsFeedError(RuntimeError):
    def __init__(self,message,code):
        super().__init__(message);self.code=code

def fanduel_source():return fanline_feed.SOURCE if fanline_feed.enabled() else BOOKS['fanduel']['source']


def in_play(game):
    if game.get('status')==2:return True
    try:return datetime.fromisoformat(game['startsAt'].replace('Z','+00:00'))<=datetime.now(timezone.utc)
    except (KeyError,ValueError,TypeError,AttributeError):return False


def board_ttl(game):
    return 60 if in_play(game) and game.get('status')!=3 else 300


def api_key():
    if os.getenv('THE_ODDS_API_KEY'):return os.environ['THE_ODDS_API_KEY']
    path=Path(os.getenv('NBA_ODDS_ENV_PATH',str(ROOT.parent/'mlb-model'/'.env')))
    try:
        for line in path.read_text().splitlines():
            if '=' not in line or line.lstrip().startswith('#'):continue
            key,value=line.split('=',1)
            if key.strip()=='THE_ODDS_API_KEY' and value.strip():return value.strip().strip('\"').strip("'")
    except OSError:pass
    raise RuntimeError('Configure THE_ODDS_API_KEY on the Python server to load FanDuel prices.')


def request_feed(path,params):
    try:
        response=requests.get('https://api.the-odds-api.com/v4/'+path,params={**params,'apiKey':api_key()},timeout=15)
        if not response.ok:
            try:code=response.json().get('error_code')
            except (ValueError,AttributeError):code=None
            if code=='OUT_OF_USAGE_CREDITS':raise OddsFeedError('The Odds API has no usage credits remaining. Fresh FanDuel prices require credits to be restored or the quota to reset.','OUT_OF_USAGE_CREDITS')
            if response.status_code==429:raise RuntimeError('The shared odds quota is currently unavailable. Try again later.')
            if response.status_code in (401,403):raise RuntimeError('The odds account could not authorize this FanDuel market.')
            raise RuntimeError('FanDuel prices are temporarily unavailable from the odds feed.')
        return response.json(),response.headers.get('x-requests-remaining')
    except (requests.RequestException,ValueError) as error:
        # Do not expose request URLs: the provider authenticates via query string.
        raise RuntimeError('The FanDuel odds feed could not be reached. Try again shortly.') from error


def load_prices(game,day,metric='PTS',refresh=False):
    if fanline_feed.enabled():return fanline_feed.load_prices(game,day,metric,refresh)
    category=PROP_CATEGORIES[metric]
    path=CACHE/f'{day}_{game["id"]}_{metric}_v2.json'
    with FEED_LOCK:
        saved=None
        try:saved=json.loads(path.read_text())
        except (OSError,ValueError):pass
        if saved:
            # Apply current target rules to snapshots saved before a rule change,
            # including the fallback used when the odds feed cannot refresh.
            saved['rows']=[row for row in saved.get('rows',[]) if row.get('metric')==metric and milestone_allowed(metric,row.get('threshold'))]
        age=time.time()-saved['cachedAt'] if saved else float('inf')
        if saved and game.get('status')==3:
            return {**saved,'warning':'Final game · saved prices remain available for reference and logging.'}
        if saved and age<(60 if refresh else board_ttl(game)):return saved
        try:
            events_path=CACHE/f'{day}_events.json'
            events=None
            try:
                value=json.loads(events_path.read_text())
                if time.time()-value['cachedAt']<300:events=value['events']
            except (OSError,ValueError):pass
            if events is None:
                events,_=request_feed('sports/basketball_nba/events',{})
                events_path.write_text(json.dumps({'cachedAt':time.time(),'events':events}))
            matching=[]
            for event in events:
                if TEAM_MAP.get(canonical_name(event['home_team']))!=game['home']['abbreviation'] or TEAM_MAP.get(canonical_name(event['away_team']))!=game['away']['abbreviation']:continue
                try:
                    delta=abs((datetime.fromisoformat(event['commence_time'].replace('Z','+00:00'))-datetime.fromisoformat(game['startsAt'].replace('Z','+00:00'))).total_seconds())
                except (KeyError,ValueError):continue
                if delta<=3600:matching.append(event)
            if len(matching)!=1:raise RuntimeError('The odds feed has no unique matching event for this NBA matchup.')
            payload,remaining=request_feed('sports/basketball_nba/events/'+matching[0]['id']+'/odds',{'bookmakers':'fanduel','markets':category['market'],'oddsFormat':'american'})
            rows=normalize_milestones(payload,metric)
            if not rows and saved and saved.get('rows'):
                # Keep the last offered contracts accessible when live markets
                # suspend or disappear; never relabel them as fresh quotes.
                return {**saved,'stale':True,'marketUnavailable':True,'warning':'FanDuel has no offered prices in this market right now. Saved prices remain selectable for reference and logging.'}
            result={'rows':rows,'metric':metric,'eventId':matching[0]['id'],'remainingCredits':remaining,'fetchedAt':datetime.now(timezone.utc).isoformat(),'cachedAt':time.time()}
            temp=path.with_suffix('.tmp');temp.write_text(json.dumps(result));temp.replace(path)
            return result
        except RuntimeError as error:
            if saved:return {**saved,'stale':True,'refreshError':str(error),'refreshErrorCode':getattr(error,'code',None),'warning':str(error)+' Saved prices remain selectable for reference and logging.'}
            raise


def set_job(key,**values):
    with JOBS_LOCK:JOBS[key].update(values)


def run_board(key,game,day,season,kind,metric,roster_loader,log_loader,priority,refresh,book='fanduel',coverage_retry=False):
    stage='market.fetch';scope=f'{book}:{game["id"]}:{metric}'
    try:
        model=model_context(day,game)
        prices=(moviodds_feed.load_prices if book=='bet365' else load_prices)(game,day,metric,refresh)
        stage='identity.resolve'
        roster=roster_loader(game['id'])
        rows=match_players(prices['rows'],roster['teams'])
        # Validate original source scope before normalizing it to the requested game.
        rows=validate_rows([{**r,'checkedAt':r.get('checkedAt') or prices['fetchedAt'],'priceStale':bool(prices.get('stale') or r.get('priceStale')),'offerUnavailable':bool(prices.get('marketUnavailable') or r.get('offerUnavailable'))} for r in rows],game,metric,book)
        for row in rows:
            row.update(id=('bet365:' if book=='bet365' else '')+f'{game["id"]}:{row["playerId"] or canonical_name(row["name"])}:{metric}:{row["threshold"]}',gameId=game['id'],gameLabel=game['away']['abbreviation']+' @ '+game['home']['abbreviation'],startsAt=game['startsAt'],gameStatus=game['status'],checkedAt=row.get('checkedAt') or prices['fetchedAt'],priceStale=bool(prices.get('stale') or row.get('priceStale')),offerUnavailable=bool(prices.get('marketUnavailable') or row.get('offerUnavailable')),
                       historyStatus='loading' if row['playerId'] else 'unmatched',tier='Loading history' if row['playerId'] else 'Name unmatched',recommendation={**model,'status':'loading' if row['playerId'] else 'unmatched','eligible':False,'estimatedHit':None})
        ids=sorted({r['playerId'] for r in rows if r['playerId']},key=lambda player:(player!=priority,player))
        source=copy.deepcopy(prices.get('coverage') or {'version':'legacy-unrecorded','book':book,'gameId':game['id'],'metric':metric,'sourceAt':prices.get('fetchedAt'),'sourceEpoch':coverage_epoch(prices.get('fetchedAt')),'status':'unknown','providerCompletenessVerified':False,'reasons':['Saved source predates coverage metadata'],'counts':{}})
        set_job(key,identityVersion=IDENTITY_VERSION,coverage=board_coverage(source,rows,game),rows=rows,totalPlayers=len(ids),pricesAt=prices['fetchedAt'],remainingCredits=prices.get('remainingCredits'),warning=prices.get('warning'),refreshError=prices.get('refreshError'),refreshErrorCode=prices.get('refreshErrorCode'),source=prices.get('source') or (fanduel_source() if book=='fanduel' else BOOKS[book]['source']),sourceProvider=prices.get('sourceProvider'),feedUsage=prices.get('feedUsage'),emptyConfirmed=prices.get('emptyConfirmed',False),unmatched=sum(r['playerId'] is None for r in rows))
        for i,player_id in enumerate(ids):
            stage='nba.history'
            logs={}
            # A failed request is not an empty season. Research filters affect
            # the historical grid only; the model always uses the slate's two
            # seasons and competition, reusing an identical request once.
            for log_season,log_kind in dict.fromkeys(((season,kind),(model['currentSeason'],model['seasonType']),(model['priorSeason'],model['seasonType']))):
                try: logs[(log_season,log_kind)]=history_for_model(log_loader(player_id,log_season,log_kind),player_id,log_season,log_kind,scope+':'+player_id+':'+log_season)
                except Exception as error:
                    logs[(log_season,log_kind)]=None
                    EVENTS.record(scope+':'+player_id+':'+log_season,stage,'incomplete',['nba-history-failed'],exceptionType=type(error).__name__)
            data=logs[(season,kind)]
            side=next(side for side in roster['teams'] if any(p['id']==player_id for p in side['players']))
            opponent=game['away' if side['side']=='home' else 'home']['abbreviation']
            member=next(p for p in side['players'] if p['id']==player_id)
            display_history=recent_performances(logs[(model['currentSeason'],model['seasonType'])],player_id,model,game['id'],metric)
            replacements={}
            for original in rows:
                if original['playerId']!=player_id:continue
                stage='model.inference'
                try:
                    row=screen_milestone(original,data['games'],opponent,side['side']) if data is not None else {**original,'historyStatus':'unavailable','flags':['Selected research history unavailable']}
                    if original.get('dataQuality',{}).get('modelBlocked'):
                        recommendation={**model,'status':'data-invalid' if any(e['confirmed'] for e in original['dataQuality']['issues']) else 'unavailable','eligible':False,'estimatedHit':None,'tier':'Input unverified','flags':[e['message'] for e in original['dataQuality']['issues']]}
                    else:recommendation=assess_leg(row,model,logs[(model['currentSeason'],model['seasonType'])],logs[(model['priorSeason'],model['seasonType'])],source_stale=bool(roster.get('scheduleStale') or side.get('stale')))
                    row.update(recommendation=recommendation,tier=recommendation['tier'],historyStale=bool(data and data.get('stale')))
                except Exception as error:
                    row={**original,'recommendation':{**model,'status':'unavailable','eligible':False,'estimatedHit':None,'tier':'Model unavailable','flags':['Inference failed; sportsbook offer retained.']},'tier':'Model unavailable','historyStatus':'unavailable'}
                    EVENTS.record(scope+':'+player_id,stage,'degraded',['inference-failed'],exceptionType=type(error).__name__)
                if in_play(game):row['tier']='History only'
                row.update(recentPerformances=display_history,displayPosition=member.get('position') or '')
                replacements[row['id']]=row
            rows=[replacements.get(row['id'],row) for row in rows]
            stage='research.forecast-archive'
            try:
                FORECAST_STORE.record(list(replacements.values()))
                EVENTS.record(scope,stage,'healthy')
            except (OSError,sqlite3.Error):
                set_job(key,forecastArchiveWarning='Pregame forecasts could not be archived. Prices and the bet journal remain available.')
                EVENTS.record(scope,stage,'degraded',['forecast-archive-failed'])
            set_job(key,rows=rows,completedPlayers=i+1,coverage=board_coverage(source,rows,game))
        stage='market.coverage-archive'
        try:
            journal=CoverageStore();profile,anomaly=journal.observe(source,rows,game)
            set_job(key,coverage=profile,coverageAnomaly=anomaly)
            if anomaly and not coverage_retry and not in_play(game) and journal.claim_retry(book,game['id'],metric):
                try:
                    # Preserve the caller's automatic/manual budget and cache
                    # policy; background anomalies must not spend its reserve.
                    checked=(moviodds_feed.load_prices if book=='bet365' else load_prices)(game,day,metric,refresh)
                    newer=checked.get('coverage') or {}
                    changed=newer.get('sourceEpoch',0)>source.get('sourceEpoch',0) or newer.get('sourceHash')!=source.get('sourceHash') and newer.get('sourceEpoch',0)>=source.get('sourceEpoch',0)
                    journal.retry_result(anomaly['id'],{'status':'new-source-snapshot' if changed else 'unchanged-or-provider-cooldown','sourceAt':checked.get('fetchedAt'),'offersResurrected':False})
                    if changed:
                        run_board(key,game,day,season,kind,metric,roster_loader,log_loader,priority,False,book,True);return
                except RuntimeError as error:
                    journal.retry_result(anomaly['id'],{'status':'refresh-failed','error':str(error)[:200],'offersResurrected':False})
        except (OSError,sqlite3.Error):
            set_job(key,coverageArchiveWarning='Coverage diagnostics could not be archived; provider completeness remains unverified.')
            EVENTS.record(scope,stage,'degraded',['coverage-archive-failed'])
        set_job(key,status='ready',finishedAt=time.time())
        with JOBS_LOCK:quality=board_quality(JOBS[key])['dataQuality']
        set_job(key,dataQuality=quality)
        EVENTS.record(scope,'market.board',quality['status'],[e['code'] for e in quality['issues']],sourceHash=source.get('sourceHash'),sourceAt=prices.get('fetchedAt'))
    except Exception as error:
        EVENTS.record(scope,stage,'unavailable',['board-stage-failed'],exceptionType=type(error).__name__)
        message=str(error) if isinstance(error,RuntimeError) else 'The prop grid could not finish loading. Retry this matchup.'
        set_job(key,status='error',error=message,refreshError=message,refreshErrorCode=getattr(error,'code',None),failureStage=stage,finishedAt=time.time())


def job_key(game_id,day,season,kind,metric,book):
    return ('bet365:' if book=='bet365' else '')+f'{day}:{game_id}:{season}:{kind}:{metric}'


def get_board(game,day,season,kind,roster_loader,log_loader,priority='',refresh=False,metric='PTS',book='fanduel'):
    if book not in BOOKS:raise ValueError('Choose FanDuel or bet365.')
    key=job_key(game['id'],day,season,kind,metric,book)
    with JOBS_LOCK:
        previous=JOBS.get(key)
        age=time.time()-previous.get('finishedAt',time.time()) if previous else float('inf')
        if previous and previous.get('identityVersion',IDENTITY_VERSION)==IDENTITY_VERSION and (previous['status']=='loading' or age<(60 if refresh else board_ttl(game))):
            result=snapshot(previous)
            result['game']=game
            for row in result['rows']:
                row['gameStatus']=game['status']
                if in_play(game):row['tier']='History only'
            return result
        JOBS[key]={'status':'loading','game':game,'date':day,'season':season,'seasonType':kind,'metric':metric,'book':book,'rows':[], 'completedPlayers':0,'totalPlayers':0,'source':fanduel_source() if book=='fanduel' else BOOKS[book]['source'],'identityVersion':IDENTITY_VERSION,'historySource':'NBA Stats via nba_api','model':model_context(day,game)}
        response=copy.deepcopy(JOBS[key])
    threading.Thread(target=run_board,args=(key,game,day,season,kind,metric,roster_loader,log_loader,priority,refresh,book),daemon=True).start()
    return response


def peek_board(game_id,day,season,kind,metric='PTS',book='fanduel'):
    """Polling an existing job must not wait behind an NBA network refresh."""
    key=job_key(game_id,day,season,kind,metric,book)
    with JOBS_LOCK:
        job=JOBS.get(key)
        if job and job.get('identityVersion',IDENTITY_VERSION)==IDENTITY_VERSION and (job['status']=='loading' or time.time()-job.get('finishedAt',0)<board_ttl(job.get('game',{}))):
            return snapshot(job)
    return None


def snapshot(job):
    result=copy.deepcopy(job)
    if result.get('sourceProvider')=='fanlinewire':result['feedUsage']=fanline_feed.current_usage()
    # A ready job can age while the user leaves the app open.
    for row in result['rows']:
        if in_play({'startsAt':row.get('startsAt'),'status':row.get('gameStatus')}):
            row['tier']='History only'
            if row.get('recommendation'):
                row['recommendation'].update(eligible=False,tier='Pregame only')
            continue
        if row.get('tier') in ('Model edge','Historical signal','Review','Below price') and (row.get('priceStale') or row.get('offerUnavailable') or not quote_is_fresh(row.get('checkedAt') or row.get('updatedAt'))):
            row['tier']='Stale price'
            if row.get('recommendation'):
                row['recommendation'].update(eligible=False,tier='Stale price')
    return board_quality(result)


def coverage_report(game_id,book):
    """Read metadata only. Never starts a feed job or loads NBA history."""
    profiles=stored_profiles(ROOT/'data/market_coverage.sqlite3',book,game_id)
    with JOBS_LOCK:
        jobs=copy.deepcopy([j for j in JOBS.values() if j.get('book')==book and j.get('game',{}).get('id')==game_id and j.get('metric') in ('PTS','REB','AST','FG3M')])
    for j in jobs:
        metric=j['metric'];c=board_coverage(j.get('coverage'),j.get('rows',[]),j['game']);c['loadStatus']=j['status'];c['anomaly']=j.get('coverageAnomaly');c['error']=j.get('error')
        if c.get('sourceEpoch',0)>=(profiles.get(metric) or {}).get('sourceEpoch',0):profiles[metric]=c
    now=time.time()
    for p in profiles.values():
        p.setdefault('loadStatus','ready');g=p.get('game') or {};limit=120 if in_play(g) and g.get('status')!=3 else 900
        if g.get('status')==3 or p.get('sourceEpoch') and (now-p['sourceEpoch']>limit or in_play(g) and p['sourceEpoch']<coverage_epoch(g.get('startsAt'))):
            p.update(status='unavailable',reasons=list(dict.fromkeys(p.get('reasons',[])+['Saved coverage observation is stale'])))
            for player in p.get('players',[]):player['available']=False
            p['counts']['availablePlayers']=0
    return {'version':'market-coverage-v1','identityVersion':IDENTITY_VERSION,'gameId':game_id,'book':book,'categories':profiles}
