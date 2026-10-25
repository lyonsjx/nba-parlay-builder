"""Bounded research calls into the existing board/odds/history implementation."""
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import timedelta
import copy,time,uuid,threading
from betlog import instant
from points import milestone_allowed,quote_is_fresh
import points_feed
from player_identity import identity_cache_current
from shadow_models import CORE
from research_state import utc
from data_quality import EVENTS,board_quality


def eligible(game,now=None,lead=0):
    try:return game.get('status')==1 and not any(w in game.get('statusText','').lower() for w in ('postpon','cancel','abandon','suspend')) and instant(game['startsAt'])>(now or utc())+timedelta(seconds=lead)
    except (KeyError,ValueError,TypeError):return False


def trusted_rows(board,book):
    return [r for r in board_quality(board)['rows'] if r.get('book')==book and str(r.get('playerId','')).isdigit()
        and r.get('gameId')==board.get('game',{}).get('id') and r.get('metric')==board.get('metric')
        and len(str(r.get('gameId','')))==10 and str(r.get('gameId','')).isdigit() and r.get('team')
        and r.get('metric') in CORE and milestone_allowed(r['metric'],r.get('threshold'),book)]


class MarketScanner:
    def __init__(self,roster_loader,log_loader):self.roster_loader=roster_loader;self.log_loader=log_loader
    def scan(self,games,day,season,kind,book,cfg,cancel=lambda:False,prior=None,on_result=lambda _:None):
        boards=[];coverage=[];prior=prior or {};history_cache={};history_locks={};cache_lock=threading.Lock()
        def work(game,metric):
            at=utc();key=(game['id'],metric);previous=prior.get(key)
            if previous and previous.get('status')=='ready' and identity_cache_current(previous.get('board',{})) and all(quote_is_fresh(r.get('checkedAt') or r.get('updatedAt'),at) for r in previous.get('board',{}).get('rows',[])):
                return board_quality(previous['board']),{**previous,'reused':True}
            deadline=time.monotonic()+cfg['marketTimeoutSeconds']
            def check():
                if cancel() or time.monotonic()>deadline or not eligible(game,lead=cfg['minimumLeadSeconds']):raise RuntimeError('Research scan cancelled or pregame deadline reached')
            def roster(*args):check();return self.roster_loader(*args)
            def log(*args):
                check()
                with cache_lock:lock=history_locks.setdefault(args,threading.Lock())
                with lock:
                    if args not in history_cache:
                        try:history_cache[args]=self.log_loader(*args)
                        except RuntimeError:history_cache[args]=None
                    if history_cache[args] is None:raise RuntimeError('NBA history unavailable in this scan; retry uses bounded backoff')
                    return history_cache[args]
            job='research:'+str(uuid.uuid4())
            with points_feed.JOBS_LOCK:points_feed.JOBS[job]={'status':'loading','game':copy.deepcopy(game),'date':day,'season':season,'seasonType':kind,'metric':metric,'book':book,'rows':[]}
            try:
                check()
                points_feed.run_board(job,game,day,season,kind,metric,roster,log,'',False,book)
                with points_feed.JOBS_LOCK:board=copy.deepcopy(points_feed.JOBS[job])
            except RuntimeError as error:board={'status':'error','error':str(error),'rows':[],'game':game,'metric':metric,'season':season,'seasonType':kind,'book':book}
            finally:
                with points_feed.JOBS_LOCK:points_feed.JOBS.pop(job,None)
            check_time=utc();rows=board.get('rows',[])
            fresh=[r for r in rows if not r.get('priceStale') and not r.get('offerUnavailable') and quote_is_fresh(r.get('checkedAt') or r.get('updatedAt'),check_time)]
            matched=trusted_rows(board,book)
            status='failed' if board.get('status')!='ready' else 'missing' if not rows else 'stale' if not fresh else 'partial' if len(fresh)!=len(rows) or len(matched)!=len(rows) or any(r.get('recommendation',{}).get('status')!='ready' for r in matched) else 'ready'
            if not eligible(game,check_time,cfg['minimumLeadSeconds']):status='expired'
            board['rows']=matched;board['researchStatus']=status
            if status in ('failed','missing','stale','expired'):board['status']='error' if status=='failed' else 'unknown'
            detail={'gameId':game['id'],'book':book,'metric':metric,'status':status,'checkedAt':check_time.isoformat(),
              'pricesAt':board.get('pricesAt'),'rows':len(rows),'matched':len(matched),'fresh':len(fresh),'unmatched':len(rows)-len(matched),
              'error':board.get('error'),'warning':board.get('warning'),'emptyConfirmed':False,
              'note':'A zero-row response without explicit provider market-presence evidence is missing, never confirmed empty.' if not rows else None,
              'board':board}
            return board,detail
        with ThreadPoolExecutor(max_workers=cfg['marketWorkers'],thread_name_prefix='research-market') as pool:
            futures={pool.submit(work,g,m):(g,m) for g in games for m in CORE}
            for future in as_completed(futures):
                g,m=futures[future];scope=f'{book}:{g["id"]}:{m}'
                try:board,detail=future.result()
                except Exception as error:
                    board={'game':g,'metric':m,'book':book,'status':'error','rows':[]}
                    detail={'gameId':g['id'],'metric':m,'book':book,'status':'failed','checkedAt':utc().isoformat(),'rows':0,'board':board,'failureStage':'market.scan','error':'Market scan failed; other categories continue.'}
                    EVENTS.record(scope,'market.scan','unavailable',['scan-failed'],exceptionType=type(error).__name__)
                boards.append(board);coverage.append(detail)
                try:
                    on_result(detail);EVENTS.record(scope,'research.scan-archive','healthy')
                except Exception as error:
                    detail.update(archiveFailed=True,failureStage='research.scan-archive',status='partial')
                    EVENTS.record(scope,'research.scan-archive','degraded',['scan-archive-failed'],exceptionType=type(error).__name__)
        boards.sort(key=lambda b:(b['game']['id'],b['metric']));coverage.sort(key=lambda c:(c['gameId'],c['metric']))
        return boards,coverage
