"""Production generated-ticket checks; deliberately separate from archived research."""
import json

def contract(leg):
    return (leg.get('book'),str(leg.get('gameId')),str(leg.get('playerId')),leg.get('metric'),leg.get('threshold'))

def validate_ticket(ticket,settings,game_id,rows=None):
    legs=ticket.get('legs',[])
    if len(legs)!=settings['legCount']:raise ValueError('Generated SGP has the wrong exact leg count')
    if {l.get('gameId') for l in legs}!={game_id}:raise ValueError('Generated SGP contains mixed games or differs from the selected matchup')
    if any(l.get('book')!=settings['book'] for l in legs):raise ValueError('Generated SGP contains mixed sportsbooks')
    keys=[contract(l) for l in legs]
    if len({k[:4] for k in keys})!=len(keys):raise ValueError('Generated SGP has duplicate or conflicting player/stat thresholds')
    if any(contract(l) not in keys for l in settings['lockedLegs']):raise ValueError('Generated SGP omitted a locked selection')
    if rows is not None:
        # Full snapshot equality prevents malformed optimizer results from inserting
        # a contract or altering its price, model or schedule after aggregation.
        originals={contract(r):[] for r in rows}
        for row in rows:originals[contract(row)].append(row)
        if any(l not in originals.get(contract(l),[]) for l in legs):raise ValueError('Generated SGP differs from its discovered market snapshot')
    def encode(v):return json.dumps(v,separators=(',',':'),ensure_ascii=False)
    identity=encode(sorted(encode([encode(list(k[:4])),k[4]]) for k in keys))
    if ticket.get('id')!=identity:raise ValueError('Generated SGP identity does not match its selections')
    return legs

def result_tickets(result):
    tickets=[result.get('primary'),*result.get('alternatives',[])]
    for values in result.get('objectives',{}).values():tickets.extend(values)
    return [t for t in tickets if t]
