"""Bonus-credit cash accounting; absent funding fields retain legacy cash behavior."""
from decimal import Decimal

def funding_terms(data):
    funding=data.get('funding','cash');returned=data.get('bonusStakeReturned',False)
    if funding not in ('cash','bonus') or type(returned) is not bool:
        raise ValueError('Choose cash or a free bet with valid stake-return terms.')
    return funding,returned if funding=='bonus' else False

def cash_outlay(ticket):
    return Decimal(0) if ticket.get('funding')=='bonus' else Decimal(str(ticket['stake']))
