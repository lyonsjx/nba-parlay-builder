"""Import already-placed bets without inventing placement times or leg prices.

Recorded-at remains the real insertion timestamp. placedOn is date-only and
never becomes a prospective forecast. Normal live logging stays in BetStore.
"""
from datetime import date,datetime,timezone
from decimal import Decimal
import json
import re
import uuid
from zoneinfo import ZoneInfo

from betlog import BetStore,amount,cash,grade_ticket,instant,odds,stamp
from points import BOOKS,milestone_allowed

TORONTO=ZoneInfo('America/Toronto')


def historical_snapshot(data):
    if not isinstance(data,dict):raise ValueError('A historical ticket is required.')
    try:
        request_id=str(uuid.UUID(str(data.get('requestId'))))
        placed_on=date.fromisoformat(data.get('placedOn',''))
    except (ValueError,TypeError):raise ValueError('Provide a request ID and bet date in YYYY-MM-DD format.')
    if placed_on>datetime.now(TORONTO).date():raise ValueError('A historical bet cannot have a future date.')
    stake=amount(data.get('stake'),'stake from $0.01 to $10,000',Decimal('.01'),Decimal('10000'))
    if stake!=stake.quantize(Decimal('.01')):raise ValueError('Stake must use at most two decimal places.')
    boost=amount(data.get('boostPercent',0),'profit boost',0,10000)
    quote=str(data.get('quotedAmerican') or '').strip()
    if not quote:raise ValueError('Historical imports require the full-ticket sportsbook quote.')
    base=odds(quote);boosted=1+(base-1)*(1+boost/100)
    book=data.get('book');raw_legs=data.get('legs')
    if book not in BOOKS:raise ValueError('Choose FanDuel or bet365.')
    if not isinstance(raw_legs,list) or not 1<=len(raw_legs)<=8:raise ValueError('Import one to eight legs.')
    legs=[];seen=set()
    for raw in raw_legs:
        if not isinstance(raw,dict) or raw.get('book',book)!=book:raise ValueError('Keep the ticket with one sportsbook.')
        game_id=str(raw.get('gameId',''));player_id=str(raw.get('playerId',''))
        metric=raw.get('metric');target=raw.get('threshold');name=str(raw.get('name') or '').strip()[:100]
        if not re.fullmatch(r'\d{10}',game_id) or not player_id.isdigit() or not name:raise ValueError('Each selection needs an NBA game, player ID and name.')
        if isinstance(target,bool) or not milestone_allowed(metric,target,book):raise ValueError('Choose a supported milestone.')
        key=(game_id,player_id,metric)
        if key in seen:raise ValueError('Keep one milestone per player and stat in each game.')
        seen.add(key);starts=instant(raw.get('startsAt')).isoformat()
        if instant(starts)>datetime.now(timezone.utc):raise ValueError('Historical imports require games that have already started.')
        american=raw.get('american')
        decimal=None
        if american is not None:
            decimal=float(odds(american))
            if book=='bet365' and raw.get('decimal') is not None:
                exact=amount(raw['decimal'],'decimal odds',Decimal('1.00001'),Decimal('100001'))
                converted=(exact-1)*100 if exact>=2 else -100/(exact-1)
                if abs(converted-Decimal(str(american)))>Decimal('.500001'):raise ValueError('Individual American and decimal odds disagree.')
                decimal=float(exact)
        elif raw.get('decimal') is not None:raise ValueError('Supply matching American odds or leave the individual price unknown.')
        legs.append({'id':('bet365:' if book=='bet365' else '')+f'{game_id}:{player_id}:{metric}:{int(target)}',
            'book':book,'gameId':game_id,'playerId':player_id,'name':name,'gameLabel':str(raw.get('gameLabel') or game_id)[:100],
            'startsAt':starts,'metric':metric,'threshold':int(target),'american':None if american is None else int(Decimal(str(american))),
            **({'decimal':decimal} if book=='bet365' and decimal is not None else {}),
            'checkedAt':None,'updatedAt':None,'priceSource':'unknown' if american is None else 'user-entered historical price'})
    status=data.get('result','pending')
    if status not in ('pending','won','lost','void'):raise ValueError('Choose pending, won, lost or void.')
    returned=(cash(amount(data.get('returned'),'actual total returned',Decimal('.01'),Decimal('1000000000'))) if status=='won'
              else 0 if status=='lost' else float(stake) if status=='void' else None)
    if status!='won' and data.get('returned') is not None:raise ValueError('Only a won ticket needs an actual return amount.')
    snapshot={'legs':legs,'book':book,'stake':float(stake),'currency':'CAD','boostPercent':float(boost),
        'quotedAmerican':int(Decimal(quote)),'priceSource':'quote','baseDecimal':float(base),'decimal':float(boosted),
        'potentialReturn':cash(stake*boosted),'notes':str(data.get('notes') or '')[:500],
        'placedOn':placed_on.isoformat(),'placementPrecision':'day','entrySource':'historical-import',
        'settlementSource':'user-reported sportsbook result' if status!='pending' else None}
    return request_id,snapshot,status,returned


class JournalStore(BetStore):
    def list(self):
        # Order date-only entries after timed entries on the same local day.
        def key(b):
            day=b.get('placedOn') or instant(b['createdAt']).astimezone(TORONTO).date().isoformat()
            return day,'' if b.get('placedOn') else b['createdAt'],b['createdAt'],b['id']
        return sorted(super().list(),key=key,reverse=True)

    def import_historical(self,data):
        request_id,ticket,status,returned=historical_snapshot(data)
        ticket['reportedResult']=status;ticket['reportedReturned']=returned
        payload=json.dumps(ticket,sort_keys=True,allow_nan=False)
        settlement=grade_ticket(ticket,{})
        for leg in settlement['legs']:
            leg.update(status='unverified' if status!='pending' else 'pending',checkedAt=None,
                reason='Historical entry; NBA individual totals have not been checked.')
        settlement.update(lastCheckedAt=None)
        if status!='pending':
            settlement.update(status=status,manual=True,returned=returned,profit=cash(Decimal(str(returned))-Decimal(str(ticket['stake']))),
                settledAt=stamp(),settlementDatePrecision='unknown',manualNote='User-reported historical sportsbook settlement; original settlement time unknown.')
        bet_id=str(uuid.uuid4());recorded_at=stamp()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            previous=db.execute('SELECT * FROM bets WHERE request_id=?',(request_id,)).fetchone()
            if previous:
                if previous['payload']!=payload:raise ValueError('This import request ID was already used for another ticket.')
                return self.decode(previous)
            db.execute('INSERT INTO bets(id,request_id,created_at,payload,settlement) VALUES(?,?,?,?,?)',
                (bet_id,request_id,recorded_at,payload,json.dumps(settlement,allow_nan=False)))
            self.event(db,bet_id,'historical_import',{'recordedAt':recorded_at,'placementDate':ticket['placedOn'],'originalTimeKnown':False,'ticket':ticket})
            if status!='pending':self.event(db,bet_id,'manual_settlement',settlement)
            return self.decode(db.execute('SELECT * FROM bets WHERE id=?',(bet_id,)).fetchone())
