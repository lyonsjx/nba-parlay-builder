"""Read-only cash reconciliation. NBA grading never proves a bookmaker payment.

All money is converted to integer cents before aggregation. Original journal
payloads, grades and events remain the evidence; this module never writes them.
"""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

VERSION = 'bet-accounting-v1'
FINAL = {'won', 'lost', 'void', 'refunded', 'cashout'}


def cents(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        v = Decimal(str(value)) * 100
        if not v.is_finite() or v < 0 or v != v.to_integral_value() or v > 100000000000:
            return None
        return int(v)
    except (InvalidOperation, ValueError, TypeError):
        return None


def timestamp(value, now):
    try:
        v = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return v.tzinfo is not None and v <= now
    except (ValueError, TypeError):
        return False


def financial_record(ticket, now=None):
    now = now or datetime.now(timezone.utc)
    r = ticket.get('settlement') or {}
    status = r.get('status', 'pending')
    stake = cents(ticket.get('stake'))
    funding = ticket.get('funding', 'cash')
    cash_stake = 0 if funding == 'bonus' else stake
    warnings = []
    scope = 'wager'
    if (ticket.get('researchOnly') is True or ticket.get('hypothetical') is True
            or ticket.get('kind', 'wager') != 'wager' or ticket.get('predictedAt')):
        scope = 'research-or-hypothetical'
    valid = stake is not None and stake > 0 and funding in ('cash', 'bonus') and ticket.get('currency', 'CAD') == 'CAD'
    if not valid:
        warnings.append('Invalid stake, funding type or currency; financial reconciliation unavailable.')
    returned = cents(r.get('returned'))
    manual = r.get('manual') is True
    consistent = (returned is not None and status in FINAL
                  and (status != 'lost' or returned == 0)
                  and (status != 'void' or returned == cash_stake)
                  and (status != 'refunded' or (cash_stake is not None and returned <= cash_stake))
                  and (status != 'won' or returned > 0))
    confirmed = (scope == 'wager' and valid and manual and consistent
                 and timestamp(r.get('settledAt'), now)
                 and r.get('cashConfirmed') is not False)
    if not confirmed and scope == 'wager':
        warnings.append('Actual sportsbook cash return is unconfirmed; NBA grades and logged odds are not proof of payment.')
    if manual and not confirmed:
        warnings.append('Manual settlement metadata is incomplete or inconsistent; check the bookmaker record.')
    calculated = returned if valid and consistent else None
    # This comparison is explicitly a mixture of confirmed amounts and automatic
    # outcomes at the original logged price. It is never a realized-money total.
    net = calculated - cash_stake if calculated is not None else None
    old_profit = r.get('profit')
    if old_profit is not None and net is not None:
        try:
            if Decimal(str(old_profit)) != Decimal(net)/100:
                warnings.append('Stored profit disagrees with return minus cash stake; original value preserved.')
        except (InvalidOperation, ValueError, TypeError):
            warnings.append('Stored profit is invalid; original value preserved.')
    books = {l.get('book') for l in ticket.get('legs', []) if l.get('book')}
    book = ticket.get('book') or (next(iter(books)) if len(books) == 1 else None)
    if book not in ('fanduel', 'bet365') or (books and books != {book}):
        warnings.append('Sportsbook identity is missing or inconsistent.')
    return {'version': VERSION, 'scope': scope, 'valid': valid, 'book': book,
            'funding': funding, 'stakeCents': stake, 'cashStakeCents': cash_stake,
            'bonusStakeCents': stake if funding == 'bonus' else 0,
            'outcome': status, 'pendingOutcome': status not in FINAL,
            'confirmed': confirmed, 'confirmationSource': 'user-reported sportsbook settlement' if confirmed else None,
            'independentlyVerified': False, 'confirmedAt': r.get('confirmedAt') or r.get('settledAt') if confirmed else None,
            'actualReturnedCents': returned if confirmed else None,
            'actualNetCents': returned-cash_stake if confirmed else None,
            'comparisonReturnedCents': calculated, 'comparisonNetCents': net,
            'comparisonBasis': 'user-confirmed' if confirmed else 'NBA outcome at logged odds' if calculated is not None else 'unresolved',
            'warnings': warnings}


def summarize(records, include_archived=False, now=None):
    active = [t for t in records if include_archived or not t.get('archived')]
    rows = [financial_record(t, now=now) for t in active]
    rows = [r for r in rows if r['scope'] == 'wager']
    confirmed = [r for r in rows if r['confirmed']]
    cash_confirmed = [r for r in confirmed if r['funding'] == 'cash']
    invalid = sum(not r['valid'] for r in rows)
    outlay = sum(r['cashStakeCents'] or 0 for r in rows)
    confirmed_stake = sum(r['cashStakeCents'] for r in confirmed)
    confirmed_return = sum(r['actualReturnedCents'] for r in confirmed)
    cash_return = sum(r['actualReturnedCents'] for r in cash_confirmed)
    comparison = [r for r in rows if r['comparisonReturnedCents'] is not None]
    comparison_stake = sum(r['cashStakeCents'] for r in comparison)
    comparison_return = sum(r['comparisonReturnedCents'] for r in comparison)
    final_rows = [r for r in rows if not r['pendingOutcome']]
    unconfirmed_final = [r for r in final_rows if not r['confirmed']]
    settled_stake = sum(r['cashStakeCents'] or 0 for r in final_rows)
    settled_reconciled = bool(final_rows) and not unconfirmed_final and all(r['valid'] for r in final_rows)
    complete = bool(rows) and len(confirmed) == len(rows) and not invalid
    return {'version': VERSION, 'tickets': len(rows), 'archivedExcluded': sum(bool(t.get('archived')) for t in records) if not include_archived else 0,
            'researchExcluded': len(active)-len(rows), 'invalidTickets': invalid,
            'totalCashStakedCents': outlay, 'bonusFaceValueCents': sum(r['bonusStakeCents'] or 0 for r in rows),
            'confirmedTickets': len(confirmed), 'unconfirmedTickets': len(rows)-len(confirmed),
            'unconfirmedFinalTickets': len(unconfirmed_final),
            'unconfirmedFinalCashTickets': sum(r['funding']=='cash' for r in unconfirmed_final),
            'unconfirmedPendingTickets': sum(r['pendingOutcome'] for r in rows),
            'settledCashStakeCents': settled_stake, 'settledReconciled': settled_reconciled,
            'realizedReturnedCents': confirmed_return if settled_reconciled else None,
            'realizedNetCents': confirmed_return-settled_stake if settled_reconciled else None,
            'realizedRoi': (confirmed_return-settled_stake)/settled_stake if settled_reconciled and settled_stake else None,
            'confirmedCashStakeCents': confirmed_stake, 'confirmedReturnedCents': confirmed_return,
            'confirmedNetCents': confirmed_return-confirmed_stake,
            'confirmedCashWagerRoi': (cash_return-confirmed_stake)/confirmed_stake if confirmed_stake else None,
            'confirmedBonusReturnedCents': sum(r['actualReturnedCents'] for r in confirmed if r['funding'] == 'bonus'),
            'complete': complete, 'grossReturnedCents': confirmed_return if complete else None,
            'netCents': confirmed_return-outlay if complete else None,
            'roi': (confirmed_return-outlay)/outlay if complete and outlay else None,
            'wins': sum(r['outcome'] == 'won' for r in rows), 'losses': sum(r['outcome'] == 'lost' for r in rows),
            'confirmedWins': sum(r['outcome'] == 'won' for r in confirmed), 'confirmedLosses': sum(r['outcome'] == 'lost' for r in confirmed),
            'pendingWagers': sum(r['pendingOutcome'] for r in rows),
            'voided': sum(r['outcome'] == 'void' for r in confirmed), 'refunded': sum(r['outcome'] == 'refunded' for r in confirmed),
            'cashouts': sum(r['outcome'] == 'cashout' for r in confirmed),
            'comparisonTickets': len(comparison), 'comparisonStakeCents': comparison_stake,
            'comparisonReturnedCents': comparison_return, 'comparisonNetCents': comparison_return-comparison_stake,
            'comparisonRoi': (comparison_return-comparison_stake)/comparison_stake if comparison_stake else None}
