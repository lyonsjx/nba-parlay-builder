"""Atomic, idempotent user-confirmed cash settlement batches. No NBA inference."""
import hashlib,json,re
from betlog import manual_settlement_result

def reconcile_many(store,data):
 if not isinstance(data,dict) or set(data)!={'requestId','confirmed','records'} or data['confirmed'] is not True:raise ValueError('Confirm that you checked every selected sportsbook record and actual cash amount.')
 if not re.fullmatch(r'[0-9a-f-]{36}',str(data['requestId'])):raise ValueError('Invalid reconciliation request identity')
 records=data['records']
 if not isinstance(records,list) or not 1<=len(records)<=50 or any(not isinstance(r,dict) for r in records):raise ValueError('Select one to fifty completed wagers')
 if len({r.get('id') for r in records})!=len(records):raise ValueError('Duplicate wager in reconciliation batch')
 fingerprint=hashlib.sha256(json.dumps(records,sort_keys=True,allow_nan=False).encode()).hexdigest()
 with store.connect() as db:
  db.execute('BEGIN IMMEDIATE');prepared=[];replayed=[]
  for r in records:
   if set(r)-{'id','status','returned','note','expectedStatus','expectedRevision'} or r.get('status') not in ('won','lost','void','refunded','cashout') or r.get('returned') in ('',None):raise ValueError('Enter the actual bookmaker result and cash return for each selected wager')
   row=db.execute('SELECT * FROM bets WHERE id=?',(r.get('id'),)).fetchone()
   if not row:raise ValueError('Wager not found; nothing was confirmed')
   ticket=store.decode(row);prior=ticket['settlement']
   if prior.get('cashConfirmationRequestId')==data['requestId']:
    if prior.get('cashConfirmationBatchHash')!=fingerprint:raise ValueError('Reconciliation identity was reused with different amounts')
    replayed.append(ticket['id']);continue
   if ticket['archived'] or ticket['accounting']['scope']!='wager' or ticket['accounting']['pendingOutcome'] or ticket['accounting']['confirmed']:raise ValueError('Only unconfirmed, completed actual wagers may enter a batch')
   if type(r.get('expectedRevision')) is not int or r.get('expectedStatus')!=prior.get('status') or r.get('expectedRevision')!=prior.get('cashRevision',0):raise ValueError('A settlement changed while you reviewed it; reload before confirming')
   result=manual_settlement_result(ticket,{**r,'confirmed':True})
   result.update(cashConfirmationRequestId=data['requestId'],cashConfirmationBatchHash=fingerprint)
   prepared.append((ticket,result))
  if replayed and prepared:raise ValueError('A reconciliation batch is inconsistent; review current records')
  for ticket,result in prepared:
   db.execute('UPDATE bets SET settlement=? WHERE id=?',(json.dumps(result,allow_nan=False),ticket['id']))
   store.event(db,ticket['id'],'manual_settlement',{**result,'previousSettlement':ticket['settlement'],'batchRequestId':data['requestId']})
 return {'ok':True,'confirmed':len(records),'idempotent':bool(replayed),'requestId':data['requestId']}
