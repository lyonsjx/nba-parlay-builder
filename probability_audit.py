"""Offline diagnosis of preserved forecasts. Never opens a database for writing."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sqlite3

from joint_evaluation import score
from shadow_pilot_evaluation import prospective
from shadow_settlement import settle


def read(path):
    path = Path(path).resolve(strict=True)
    db = sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True)
    db.row_factory = sqlite3.Row
    return db


def contract(leg):
    return (str(leg['gameId']), str(leg['playerId']), leg['metric'], int(leg['threshold']))


def scores(rows):
    return score([r['p'] for r in rows], [r['y'] for r in rows])


def groups(rows, field):
    result = defaultdict(list)
    for row in rows:
        result[str(row[field])].append(row)
    return {k: scores(v) for k, v in sorted(result.items())}


def validate_ticket(payload, saved, boxes, checked_at):
    """Require exact contract joins, recompute outcomes, and audit the product."""
    legs = payload['legs']
    if len({contract(l) for l in legs}) != len(legs):
        raise ValueError('duplicate_contract')
    actual = settle(legs, boxes, checked_at)
    if actual['outcome'] != saved['outcome'] or actual['status'] != saved['status']:
        raise ValueError('ticket_outcome_mismatch')
    old = {l['id']: l for l in saved['legs']}
    if len(old) != len(legs) or set(old) != {l['id'] for l in legs}:
        raise ValueError('settlement_identity_mismatch')
    for leg in actual['legs']:
        if any(leg.get(k) != old[leg['id']].get(k)
               for k in ('gameId', 'playerId', 'actual', 'status')):
            raise ValueError('leg_outcome_mismatch')
    marginals = [l['recommendation']['estimatedHit'] / 100 for l in legs]
    if any(not math.isfinite(p) or not 0 < p < 1 for p in marginals):
        raise ValueError('invalid_marginal')
    product = math.prod(marginals)
    if abs(product - payload['models']['A']['probability']) > 1e-10:
        raise ValueError('marginal_product_mismatch')
    return actual


def audit(folder):
    folder = Path(folder)
    with read(folder / 'forecasts.sqlite3') as db:
        representatives = {}
        for row in db.execute('SELECT * FROM mh_contracts ORDER BY group_key,key'):
            value = {**json.loads(row['payload']), 'y': row['outcome'], 'state': row['state']}
            key = (abs(value['p'] - .8), value['threshold'], value['predictedAt'], value['id'])
            old = representatives.get(row['group_key'])
            if old is None or key < old[0]:
                representatives[row['group_key']] = (key, value)
    marginal = [v for _, v in representatives.values() if v['state'] in ('won', 'lost')]
    weighted_legs, tickets = [], []
    unique_legs = {}
    excluded = Counter()
    now = datetime.now(timezone.utc)
    with read(folder / 'shadow_forecasts.sqlite3') as db:
        boxes = {r['game_id']: json.loads(r['payload'])
                 for r in db.execute('SELECT game_id,payload FROM final_games')}
        rows = db.execute('''SELECT f.*,c.payload AS receipt FROM forecasts f
            LEFT JOIN pilot_commits c ON c.forecast_id=f.id WHERE f.is_primary=1
            ORDER BY f.predicted_at,f.id''')
        seen = set()
        for row in rows:
            p = json.loads(row['payload'])
            p.update(id=row['id'], commitReceipt=json.loads(row['receipt']) if row['receipt'] else None)
            if not prospective(p):
                excluded['not_valid_prospective_receipt'] += 1
                continue
            identity = (p['book'], p['slate'], p['identity'], p['pilot']['policySha256'])
            if identity in seen:
                excluded['duplicate_ticket'] += 1
                continue
            seen.add(identity)
            if row['state'] not in ('won', 'lost'):
                excluded[row['state']] += 1
                continue
            saved = json.loads(row['settlement'])
            if saved['status'] != row['state']:
                raise ValueError('stored_settlement_state_mismatch')
            actual = validate_ticket(p, saved, boxes, now)
            graded = {l['id']: l for l in actual['legs']}
            for leg in p['legs']:
                rec = leg['recommendation']
                value = {'p': rec['estimatedHit'] / 100, 'y': int(graded[leg['id']]['status'] == 'won'),
                         'metric': leg['metric'], 'book': p['book'], 'roleChanged': rec['roleChanged'],
                         'currentGames': rec['current']['n'], 'date': p['slate']}
                weighted_legs.append(value)
                # Earliest prediction for each NBA event, across tickets AND books.
                key = contract(leg)
                if key in unique_legs and unique_legs[key]['y'] != value['y']:
                    raise ValueError('conflicting_cross_ticket_outcome')
                unique_legs.setdefault(key, value)
            tickets.append({'p': p['models']['A']['probability'], 'y': saved['outcome'],
                            'hybrid': p['models']['H']['probability'], 'book': p['book'], 'date': p['slate'],
                            'legs': len(p['legs']), 'selectedModel': p['models']['H']['selectedKey'],
                            'samePlayer': len({l['playerId'] for l in p['legs']}) < len(p['legs'])})
    unique = list(unique_legs.values())
    return {'createdAt': now.isoformat(), 'snapshot': str(folder),
            'interpretation': 'Diagnostic only. Current season is never a training input. Ticket populations overlap; no independent-sample inference.',
            'settlementAudit': {'ticketsRegraded': len(tickets), 'legEntriesRegraded': len(weighted_legs),
                                'mismatches': 0, 'baselineProductsMatched': len(tickets)},
            'excluded': dict(excluded),
            'individualRepresentatives': {'overall': scores(marginal), 'byMetric': groups(marginal, 'metric')},
            'ticketLegsCountedPerSelection': {'overall': scores(weighted_legs), 'byMetric': groups(weighted_legs, 'metric')},
            'ticketUniqueContractsEarliestAcrossBooks': {'overall': scores(unique), 'byMetric': groups(unique, 'metric'),
                                                        'byRoleChanged': groups(unique, 'roleChanged')},
            'tickets': {'baseline': scores(tickets), 'hybrid': scores([{**r, 'p': r['hybrid']} for r in tickets]),
                        'byDate': groups(tickets, 'date'), 'bySize': groups(tickets, 'legs'),
                        'bySamePlayer': groups(tickets, 'samePlayer'), 'byHybridSelection': groups(tickets, 'selectedModel')},
            'limits': ['Final-box cache is a single provider, not independent outcome verification.',
                       'Separate backup databases are individually consistent, not one cross-database transaction.',
                       'Individual representatives include both books and share NBA outcomes.',
                       'All target probabilities are conditional on an appearance; sportsbook void rules differ.']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    report = audit(args.snapshot)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x') as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(json.dumps({'output': str(args.output), 'audit': report['settlementAudit'],
                      'uniqueLegs': report['ticketUniqueContractsEarliestAcrossBooks']['overall'],
                      'tickets': {k: v for k, v in report['tickets'].items() if k in ('baseline', 'hybrid')}}, indent=2))
