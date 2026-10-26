"""Server lifetime settlement; shared NBA loader plus durable final-box cache."""
from datetime import timedelta
import threading
from betlog import grade_leg, instant
from shadow_forecasts import stamp


def settle(legs,games,now=None):
    now=now or stamp();results=[];all_final=True
    for leg in legs:
        game=games.get(leg['gameId']);reason=None
        if game and game.get('id')!=leg['gameId']:
            item={'status':'review_required','reason':'identification_mismatch'};all_final=False
        elif game and any(w in str(game.get('statusText','')).lower() for w in ('postpon','cancel','abandon')):
            item={'status':'ungradable','reason':'postponed_or_cancelled'}
        elif not game:
            item={'status':'pending' if instant(leg['startsAt'])>now else 'awaiting_data','reason':'pregame' if instant(leg['startsAt'])>now else 'missing_box_score'};all_final=False
        elif game.get('status')!=3:
            item={'status':'pending','reason':'incomplete_game'};all_final=False
        else:
            graded=grade_leg(leg,game,now.isoformat())
            item={**graded,'reason':'appearance_hit' if graded['status']=='won' else 'appearance_miss' if graded['status']=='lost' else 'missing_final_statistics'}
            if graded['status']=='review':
                player=game.get('players',{}).get(leg['playerId'])
                if not player:item.update(status='ungradable',reason='missing_player_appearance')
                elif player.get('played') is False:item.update(status='ungradable',reason='did_not_appear')
                elif player.get('played') is not True:item.update(status='review_required',reason='participation_unconfirmed')
                else:item.update(status='awaiting_data',reason='missing_final_statistics')
        results.append({'id':leg['id'],'gameId':leg['gameId'],'playerId':leg['playerId'],**item,
                        'source':game.get('source','NBA Stats') if game else 'NBA Stats','sourceAt':game.get('fetchedAt') if game else None})
    states={r['status'] for r in results}
    # Missing participation anywhere prevents a complete win/loss, even with a miss elsewhere.
    state=('review_required' if 'review_required' in states else 'awaiting_data' if 'awaiting_data' in states else 'pending') if not all_final else (
        'ungradable' if 'ungradable' in states else 'review_required' if 'review_required' in states else 'awaiting_data' if 'awaiting_data' in states else 'lost' if 'lost' in states else 'won')
    return {'status':state,'outcome':int(state=='won') if state in ('won','lost') else None,'legs':results,
            'allGamesFinal':all_final,'checkedAt':now.isoformat(),'policy':'Conditional on confirmed appearance; not bookmaker settlement.'}


class ShadowSettler:
    def __init__(self,store,loader):
        self.store=store;self.loader=loader;self.lock=threading.Lock();self.stop_event=threading.Event()
        self.state={'running':False,'lastFinishedAt':None,'error':None,'gamesChecked':0}
    def status(self):return dict(self.state)
    def run_once(self,now=None):
        if not self.lock.acquire(blocking=False):return
        now=now or stamp();self.state.update(running=True,error=None,gamesChecked=0)
        try:
            rows=[]
            for r in self.store.settlement_records():
                if not r['eligible']:continue
                if r['state'] in ('won','lost','ungradable') and now-instant(r['predictedAt'])>timedelta(days=7):continue
                if r['checkedAt'] and (now-instant(r['checkedAt'])).total_seconds()<self.store.controls.settlement:continue
                if any(instant(l['startsAt'])<=now for l in r['legs']):rows.append(r)
            games={}
            for r in rows:
                for l in r['legs']:
                    key=l['gameId']
                    if key in games or instant(l['startsAt'])>now:continue
                    saved=self.store.cached_game(key)
                    try:
                        if saved and (now-instant(saved['shadowCheckedAt'])).total_seconds()<21600:game=saved
                        else:
                            game=self.loader(key,False)
                            if game.get('id')!=key:raise ValueError('identification_mismatch')
                            game={**game,'shadowCheckedAt':now.isoformat()}
                            self.store.save_game(game,now)
                        games[key]=game
                    except ValueError:games[key]={'id':'mismatch','status':None}
                    except Exception:games[key]=saved
                    self.state['gamesChecked']+=1
            self.store.save_settlements(((r['id'],settle(r['legs'],games,now)) for r in rows),now)
            self.store.maintain(now)
        except Exception as e:self.state['error']=str(e)
        finally:
            self.state.update(running=False,lastFinishedAt=now.isoformat());self.lock.release()
    def start(self):
        def loop():
            while not self.stop_event.is_set():
                self.run_once();self.stop_event.wait(self.store.controls.settlement)
        threading.Thread(target=loop,name='courtside-shadow-settlement',daemon=True).start()
