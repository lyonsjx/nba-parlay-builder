"""Race-safe duplicate review for the live journal; frozen settlement code is reused."""
import json,uuid
from historical_bets import JournalStore
from betlog import ticket_snapshot,grade_ticket,stamp

def identity(ticket):
    return (ticket.get('book') or ticket['legs'][0]['book'],ticket.get('funding','cash'),ticket['stake'],ticket.get('boostPercent',0),ticket.get('bonusStakeReturned',False),
            tuple(sorted((l['gameId'],l.get('playerId') or l['name'],l['metric'],l['threshold']) for l in ticket['legs'])))
class DuplicateBet(ValueError):
    def __init__(self,bets):super().__init__('A matching ticket is already in your bet log.');self.bets=bets
class GuardedJournalStore(JournalStore):
    def create(self,data):
        request_id,ticket=ticket_snapshot(data)
        meta=data.get('quoteObservation')
        if meta is not None:
            from sgp_feedback import ticket_id
            from points import decimal_odds
            from betlog import instant
            if not isinstance(meta,dict) or meta.get('sourceType')!='user-observation' or meta.get('ticketId')!=ticket_id(data['legs']) or meta.get('book')!=ticket['book'] or float(meta.get('american'))!=float(data.get('quotedAmerican')):raise ValueError('Quote observation does not match the logged ticket')
            instant(meta.get('observedAt'));decimal_odds(meta['american'])
            ticket['quoteObservation']={k:meta[k] for k in ('ticketId','book','american','observedAt','sourceType','terms','allLegsAccepted','needsCheck') if k in meta}
        allow=data.get('allowDuplicate',False)
        if type(allow) is not bool:raise ValueError('Choose whether to log another ticket separately.')
        duplicate_of=data.get('duplicateOf')
        if allow:
            try:duplicate_of=str(uuid.UUID(str(duplicate_of)))
            except ValueError:raise ValueError('Review an existing matching ticket before logging another.')
            ticket['duplicateOf']=duplicate_of
        payload=json.dumps(ticket,allow_nan=False,sort_keys=True)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            previous=db.execute('SELECT * FROM bets WHERE request_id=?',(request_id,)).fetchone()
            if previous:
                if previous['payload']!=payload:raise ValueError('This logging request was already used for a different ticket.')
                return self.decode(previous)
            matching=[];reviewed=False
            for row in db.execute('SELECT * FROM bets'):
                bet=self.decode(row)
                if identity(bet)!=identity(ticket):continue
                if bet['id']==duplicate_of:reviewed=True
                if not bet['archived']:matching.append(bet)
            if allow and not reviewed:raise ValueError('The reviewed ticket no longer matches. Review the duplicate warning again.')
            if matching and not allow:raise DuplicateBet(sorted(matching,key=lambda b:b['createdAt']))
            initial=grade_ticket(ticket,{})
            for leg in initial['legs']:leg.update(reason='Waiting for final NBA box score.',checkedAt=None)
            initial['lastCheckedAt']=None
            bet_id=str(uuid.uuid4());db.execute('INSERT INTO bets (id,request_id,created_at,payload,settlement) VALUES (?,?,?,?,?)',(bet_id,request_id,stamp(),payload,json.dumps(initial)))
            self.event(db,bet_id,'logged',ticket)
            if allow:self.event(db,bet_id,'duplicate_explicitly_confirmed',{'duplicateOf':duplicate_of})
            return self.decode(db.execute('SELECT * FROM bets WHERE id=?',(bet_id,)).fetchone())
