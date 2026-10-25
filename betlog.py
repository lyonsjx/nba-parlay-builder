"""Durable ticket snapshots and final-box-score grading for the local bet journal."""
from datetime import datetime, timezone
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from pathlib import Path
import json
import math
import re
import sqlite3
import threading
import uuid

from points import PROP_CATEGORIES, BOOKS, decimal_odds, milestone_allowed
from bet_funding import funding_terms,cash_outlay
from bet_accounting import financial_record

STAT_FIELDS = {'PTS':('points',), 'REB':('reboundsTotal',), 'AST':('assists',),
               'FG3M':('threePointersMade',), 'STL':('steals',), 'BLK':('blocks',),
               'TOV':('turnovers',), 'PRA':('points','reboundsTotal','assists'),
               'PR':('points','reboundsTotal'), 'PA':('points','assists'), 'RA':('reboundsTotal','assists')}


def stamp():
    return datetime.now(timezone.utc).isoformat()


def instant(value):
    try:
        result = datetime.fromisoformat(str(value).replace('Z','+00:00'))
        if result.tzinfo is None:
            raise ValueError()
        return result
    except (ValueError, TypeError):
        raise ValueError('A valid game start time with a timezone is required.')


def amount(value, label, minimum, maximum):
    try:
        result = Decimal(str(value))
        if not result.is_finite() or not minimum <= result <= maximum:
            raise ValueError()
        return result
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f'Enter a valid {label}.')


def cash(value):
    with localcontext() as context:
        context.prec = 64
        return float(Decimal(str(value)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP))


def odds(value):
    try:
        decimal_odds(value)  # Share the grid's American-odds validation.
        if abs(float(value)) > 10000000:
            raise ValueError()
    except (TypeError,ValueError,OverflowError):
        raise ValueError('Enter valid American odds with an absolute value from 100 to 10,000,000.')
    number = Decimal(str(value))
    return 1 + number/100 if number > 0 else 1 + 100/abs(number)


def ticket_snapshot(data):
    if not isinstance(data, dict):
        raise ValueError('A ticket is required.')
    funding,bonus_returned=funding_terms(data)
    try:
        request_id = str(uuid.UUID(str(data.get('requestId'))))
    except ValueError:
        raise ValueError('A valid logging request ID is required.')
    stake = amount(data.get('stake'), 'stake from $0.01 to $10,000', Decimal('.01'), Decimal('10000'))
    if stake != stake.quantize(Decimal('.01')):
        raise ValueError('Stake must use cents, with at most two decimal places.')
    boost = amount(data.get('boostPercent',0), 'boost from 0% to 10,000%', 0, 10000)
    raw_legs = data.get('legs')
    if not isinstance(raw_legs,list) or not 1 <= len(raw_legs) <= 8:
        raise ValueError('Log a ticket with one to eight legs.')
    legs, seen, leg_prices = [], set(), []
    book = None
    for raw in raw_legs:
        if not isinstance(raw,dict) or raw.get('book') not in BOOKS:
            raise ValueError('Choose FanDuel or bet365 milestone legs.')
        if book is not None and raw['book'] != book:
            raise ValueError('Keep each ticket with one sportsbook.')
        book = raw['book']
        game_id, player_id = str(raw.get('gameId','')), str(raw.get('playerId') or '')
        metric, target = raw.get('metric','PTS'), raw.get('threshold')
        if not re.fullmatch(r'\d{10}',game_id) or (player_id and not player_id.isdigit()):
            raise ValueError('A valid NBA game and player ID are required.')
        if isinstance(target,bool) or not milestone_allowed(metric,target,book) or target > 1000:
            raise ValueError('Choose a supported stat milestone.')
        name = str(raw.get('name') or '').strip()[:100]
        if not name:
            raise ValueError('Each leg needs a player name.')
        identity = (game_id,player_id or name,metric)
        if identity in seen:
            raise ValueError('Keep one target per player and stat in a ticket.')
        seen.add(identity)
        starts_at = instant(raw.get('startsAt')).isoformat()
        leg_price = odds(raw.get('american'))
        if book == 'bet365' and raw.get('decimal') is not None:
            leg_price = amount(raw['decimal'],'decimal odds',Decimal('1.00001'),Decimal('100001'))
            american = (leg_price-1)*100 if leg_price>=2 else -100/(leg_price-1)
            if abs(american-Decimal(str(raw['american']))) > Decimal('.500001'):
                raise ValueError('Decimal odds do not match the displayed American price.')
        leg_prices.append(leg_price)
        legs.append({'id':('bet365:' if book=='bet365' else '')+f'{game_id}:{player_id or name}:{metric}:{int(target)}',
                     'gameId':game_id, 'playerId':player_id or None, 'name':name,
                     'gameLabel':str(raw.get('gameLabel') or game_id)[:100], 'startsAt':starts_at,
                     'metric':metric, 'threshold':int(target), 'american':int(Decimal(str(raw['american']))),
                     'book':book, **({'decimal':float(leg_price)} if book=='bet365' else {}), 'checkedAt':raw.get('checkedAt'), 'updatedAt':raw.get('updatedAt')})
    quote = str(data.get('quotedAmerican') or '').strip()
    same_game = len({leg['gameId'] for leg in legs}) < len(legs)
    source = 'quote' if quote else 'estimate' if same_game else 'independent'
    base = odds(quote) if quote else math.prod(leg_prices)
    boosted = 1 + (base-1)*(1+boost/100)
    ticket={'legs':legs, 'book':book, 'stake':float(stake), 'currency':'CAD', 'boostPercent':float(boost),
                        'quotedAmerican':int(Decimal(quote)) if quote else None, 'priceSource':source,
                        'baseDecimal':float(base), 'decimal':float(boosted),
                        'potentialReturn':cash(stake*boosted), 'notes':str(data.get('notes') or '')[:500]}
    if funding=='bonus':
        ticket.update(funding='bonus',bonusStakeReturned=bonus_returned,cashOutlay=0,
                      potentialReturn=cash(stake*(boosted-(0 if bonus_returned else 1))))
    return request_id,ticket


def normalize_final_box(summary_payload, traditional_payload=None):
    game = summary_payload.get('boxScoreSummary') or {}
    game_id = str(game.get('gameId') or '')
    if not re.fullmatch(r'\d{10}',game_id) or game.get('gameStatus') not in (1,2,3):
        raise ValueError('NBA returned an unrecognized game summary.')
    result = {'id':game_id, 'status':game['gameStatus'], 'statusText':game.get('gameStatusText') or '', 'players':{}}
    if result['status'] != 3:
        return result
    box = (traditional_payload or {}).get('boxScoreTraditional') or {}
    if str(box.get('gameId')) != game_id:
        raise ValueError('NBA final box score does not match the requested game.')
    for side in ('homeTeam','awayTeam'):
        rows = (box.get(side) or {}).get('players')
        if not isinstance(rows,list) or not rows:
            raise ValueError('NBA final box score is incomplete.')
        for player in rows:
            player_id = str(player.get('personId') or '')
            if not player_id.isdigit():
                continue
            stats = player.get('statistics') or {}
            minutes = str(stats.get('minutes') or '').strip()
            comment = str(player.get('comment') or '')
            dnp = bool(re.search(r'\b(DNP|DND|NWT|INACTIVE)\b|DID NOT',comment,re.I))
            played = False if dnp else None
            if not dnp and re.fullmatch(r'\d+:\d+(?:\.\d+)?',minutes):
                mins, secs = minutes.split(':',1)
                if float(mins)*60 + float(secs) > 0:
                    played = True
            result['players'][player_id] = {'played':played, 'statistics':stats, 'comment':comment}
    return result


def grade_leg(leg, game, checked_at):
    result = {'id':leg['id'], 'status':'pending', 'actual':None, 'checkedAt':checked_at}
    if game is None:
        return {**result,'reason':'Game has not started.' if instant(leg['startsAt'])>instant(checked_at) else 'NBA Stats unavailable; will retry automatically.'}
    if game.get('id') != leg['gameId']:
        raise ValueError('Refusing to grade a leg against another NBA game.')
    result.update(source='NBA Stats', sourceAt=game.get('fetchedAt'), gameStatus=game['status'])
    if game['status'] != 3:
        return {**result,'reason':game.get('statusText') or 'Waiting for final box score.'}
    player = game.get('players',{}).get(leg['playerId'])
    if not player:
        return {**result,'status':'review','reason':'Player missing from final box score. Check bookmaker settlement.'}
    if player.get('played') is not True:
        reason = 'DNP — check bookmaker void rules.' if player.get('played') is False else 'Participation unconfirmed — check bookmaker settlement.'
        return {**result,'status':'review','reason':reason}
    values = [player['statistics'].get(field) for field in STAT_FIELDS[leg['metric']]]
    if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<0 or v!=int(v) for v in values):
        return {**result,'status':'review','reason':'Final box score is missing a required statistic.'}
    actual = sum(values)
    return {**result,'actual':actual, 'status':'won' if actual >= leg['threshold'] else 'lost','reason':'Final box score, including overtime.'}


def grade_ticket(ticket, games, checked_at=None):
    checked_at = checked_at or stamp()
    results = [grade_leg(leg,games.get(leg['gameId']),checked_at) for leg in ticket['legs']]
    states = {leg['status'] for leg in results}
    status = 'review' if 'review' in states else 'pending' if 'pending' in states else 'lost' if 'lost' in states else 'won'
    returned = ticket['potentialReturn'] if status=='won' else 0 if status=='lost' else None
    return {'status':status,'legs':results,'returned':returned,
            'profit':cash(Decimal(str(returned))-cash_outlay(ticket)) if returned is not None else None,
            'manual':False,'lastCheckedAt':checked_at}



def manual_settlement_result(ticket, data):
    status = data.get('status')
    if status not in ('won','lost','void','refunded','cashout','auto'):
        raise ValueError('Choose won, lost, void, refunded, cash-out or automatic grading.')
    if 'confirmed' in data and data['confirmed'] is not True and status != 'auto':
        raise ValueError('Confirm the actual sportsbook result and cash return before saving.')
    result = dict(ticket['settlement'])
    if status=='auto':
        result.update(manual=False,status='pending',returned=None,profit=None,settledAt=None,lastCheckedAt=None)
        for key in ('cashConfirmed','confirmedAt','cashSettlementSource','cashRevision'):
            result.pop(key,None)
    else:
        if status in ('won','refunded','cashout'):
            raw = amount(data.get('returned'),'actual cash return',Decimal('.01') if status=='won' else Decimal('0'),Decimal('1000000000'))
            if raw != raw.quantize(Decimal('.01')):
                raise ValueError('Actual cash return must use at most two decimal places.')
            if status=='refunded' and raw > cash_outlay(ticket):
                raise ValueError('A refund cannot exceed the original cash stake; use the actual bookmaker outcome.')
            returned = cash(raw)
        else:
            returned = float(cash_outlay(ticket)) if status=='void' else 0
            if data.get('returned') is not None and amount(data['returned'],'actual cash return',0,1000000000) != Decimal(str(returned)):
                raise ValueError('Cash returned must be zero for a loss or the cash stake for a full void.')
        confirmed_at=stamp()
        result.update(status=status,manual=True,returned=returned,profit=cash(Decimal(str(returned))-cash_outlay(ticket)),settledAt=confirmed_at,manualNote=str(data.get('note') or '')[:300],
                      cashConfirmed=True,confirmedAt=confirmed_at,cashSettlementSource='user-reported sportsbook settlement',cashRevision=int(result.get('cashRevision',0))+1)
    return result

class BetStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            db.executescript('''
              CREATE TABLE IF NOT EXISTS bets (
                id TEXT PRIMARY KEY, request_id TEXT UNIQUE NOT NULL, created_at TEXT NOT NULL,
                archived INTEGER NOT NULL DEFAULT 0, payload TEXT NOT NULL, settlement TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS bet_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, bet_id TEXT NOT NULL, at TEXT NOT NULL,
                kind TEXT NOT NULL, details TEXT NOT NULL);
            ''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path,timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def decode(row):
        ticket = {'id':row['id'],'createdAt':row['created_at'],'archived':bool(row['archived']),
                  **json.loads(row['payload']),'settlement':json.loads(row['settlement'])}
        ticket['accounting'] = financial_record(ticket)
        return ticket

    @staticmethod
    def event(db, bet_id, kind, details):
        db.execute('INSERT INTO bet_events (bet_id,at,kind,details) VALUES (?,?,?,?)',
                   (bet_id,stamp(),kind,json.dumps(details,allow_nan=False)))

    def list(self):
        with self.connect() as db:
            return [self.decode(row) for row in db.execute('SELECT * FROM bets ORDER BY created_at DESC,id DESC')]

    def create(self, data):
        request_id, ticket = ticket_snapshot(data)
        payload = json.dumps(ticket,allow_nan=False,sort_keys=True)
        initial = grade_ticket(ticket,{})
        for leg in initial['legs']:
            leg['reason'] = 'Waiting for final NBA box score.'
            leg['checkedAt'] = None
        initial['lastCheckedAt'] = None
        bet_id, created_at = str(uuid.uuid4()), stamp()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            previous = db.execute('SELECT * FROM bets WHERE request_id=?',(request_id,)).fetchone()
            if previous:
                if previous['payload'] != payload:
                    raise ValueError('This logging request was already used for a different ticket.')
                return self.decode(previous)
            db.execute('INSERT INTO bets (id,request_id,created_at,payload,settlement) VALUES (?,?,?,?,?)',
                       (bet_id,request_id,created_at,payload,json.dumps(initial)))
            self.event(db,bet_id,'logged',ticket)
            return self.decode(db.execute('SELECT * FROM bets WHERE id=?',(bet_id,)).fetchone())

    def save_result(self, bet_id, settlement):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM bets WHERE id=?',(bet_id,)).fetchone()
            if not row or row['archived'] or json.loads(row['settlement']).get('manual'):
                return
            old = json.loads(row['settlement'])
            def signature(item):
                return (item['status'],item.get('returned'),[(leg['id'],leg['status'],leg.get('actual'),leg.get('reason')) for leg in item['legs']])
            settlement['settledAt'] = (old.get('settledAt') or stamp()) if settlement['status'] in ('won','lost') else None
            if signature(old) != signature(settlement):
                self.event(db,bet_id,'graded',settlement)
            db.execute('UPDATE bets SET settlement=? WHERE id=?',(json.dumps(settlement,allow_nan=False),bet_id))

    def archive(self, bet_id, archived):
        with self.connect() as db:
            row = db.execute('SELECT * FROM bets WHERE id=?',(bet_id,)).fetchone()
            if not row:
                raise ValueError('Ticket not found.')
            db.execute('UPDATE bets SET archived=? WHERE id=?',(int(archived),bet_id))
            self.event(db,bet_id,'archived' if archived else 'restored',{})

    def settle_manually(self, bet_id, data):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM bets WHERE id=?',(bet_id,)).fetchone()
            if not row:raise ValueError('Ticket not found.')
            ticket=self.decode(row);result=manual_settlement_result(ticket,data)
            db.execute('UPDATE bets SET settlement=? WHERE id=?',(json.dumps(result,allow_nan=False),bet_id))
            self.event(db,bet_id,'manual_settlement' if data.get('status')!='auto' else 'automatic_grading_restored',{**result,'previousSettlement':ticket['settlement']})

    def reconcile_many(self,data):
        # Explicit human-confirmed actual amounts only; never infer payments.
        from reconciliation import reconcile_many
        return reconcile_many(self,data)



class BetChecker:
    """Run only while this server runs; unresolved tickets resume after restart."""
    def __init__(self, store, loader):
        self.store, self.loader = store, loader
        self.lock = threading.Lock()
        self.state = {'running':False,'lastFinishedAt':None,'checkedGames':0,'unavailableGames':0}

    def status(self):
        with self.lock:
            return dict(self.state)

    def kick(self, force=False):
        with self.lock:
            if self.state['running']:
                return False
            self.state.update(running=True,checkedGames=0,unavailableGames=0)
        threading.Thread(target=self.run,args=(force,),daemon=True).start()
        return True

    def run(self, force=False):
        try:
            now = datetime.now(timezone.utc)
            tickets = []
            for ticket in self.store.list():
                result = ticket['settlement']
                if ticket['archived'] or result.get('manual'):
                    continue
                unresolved = result['status']=='pending' or any(leg['status']=='pending' for leg in result['legs'])
                recent = (now-instant(ticket['createdAt'])).total_seconds() < 172800
                last = result.get('lastCheckedAt')
                if (unresolved or (force and recent)) and (force or not last or (now-instant(last)).total_seconds()>=180):
                    if any(instant(leg['startsAt'])<=now for leg in ticket['legs']):
                        tickets.append(ticket)
            games = {}
            for ticket in tickets:
                for leg in ticket['legs']:
                    game_id = leg['gameId']
                    if game_id in games or instant(leg['startsAt'])>now:
                        continue
                    try:
                        game = self.loader(game_id,force)
                        if game.get('id')!=game_id:
                            raise ValueError('Mismatched box score.')
                        games[game_id] = game
                    except Exception:
                        games[game_id] = None
                    with self.lock:
                        self.state['checkedGames'] += 1
                        self.state['unavailableGames'] += int(games[game_id] is None)
            for ticket in tickets:
                self.store.save_result(ticket['id'],grade_ticket(ticket,games))
        finally:
            with self.lock:
                self.state.update(running=False,lastFinishedAt=stamp())

    def start(self):
        def loop():
            while True:
                self.kick()
                threading.Event().wait(60)
        threading.Thread(target=loop,daemon=True).start()
