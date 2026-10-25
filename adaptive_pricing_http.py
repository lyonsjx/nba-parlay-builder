"""Additive private pricing evidence adapter. No pricing/inference/activation hook."""
import copy,json,sqlite3,uuid
from urllib.parse import urlsplit
from access_policy import allowed_request
from pricing_dataset import stamp,epoch,digest,clean_legs,number
from pricing_store import PricingStore
from pricing_archive import PricingArchive,PricingMaintenance,compatibility_rows,wager_row
from pricing_collection import quote_checks

def cache_identity(legs,at):
    """Enrich only an identical price snapshot already cached before observation."""
    from points_feed import JOBS,JOBS_LOCK
    result=clean_legs(legs)
    with JOBS_LOCK:
        for leg in result:
            leg['identityStatus']='unverified';leg.pop('team',None);leg.pop('teamId',None);leg['evidence']={}
            for board in JOBS.values():
                match=next((r for r in board.get('rows',[]) if all(str(r.get(k))==str(leg.get(k)) for k in ('book','gameId','playerId','metric','threshold','american','checkedAt')) and epoch(r.get('checkedAt')) is not None and epoch(r['checkedAt'])<=at),None)
                if match:
                    for k in ('team','teamId','identityStatus','identityVersion','identityMethod','sourceProvider','sourceFixtureId','sourceMarketId','sourceSelectionId'):
                        if k in match:leg[k]=copy.deepcopy(match[k])
                    break
    return result

def attach_pricing(base,root,research):
    store=PricingStore(root/'data/sgp_pricing_research.sqlite3');archive=PricingArchive(root,store)
    if research:research.maintenance=PricingMaintenance(research.maintenance,archive)
    lab=getattr(base,'automatic',None)
    class PricingHandler(base):
        def do_GET(self):
            path=urlsplit(self.path).path
            if path!='/api/pricing/research':return super().do_GET()
            if not allowed_request(self.headers.get('Host','')):return self.send_json({'error':'Use the private Courtside app'},403)
            try:
                report={**store.report(),'quoteChecks':quote_checks(store.report(),lab) if lab else []}
                return self.send_json(report)
            except (OSError,sqlite3.Error,ValueError,KeyError):return self.send_json({'error':'Pricing evidence temporarily unavailable; original quote records remain intact'},503)
        def do_POST(self):
            path=urlsplit(self.path).path
            if path not in ('/api/pricing/observations','/api/pricing/checks/quote'):return super().do_POST()
            if not allowed_request(self.headers.get('Host',''),self.headers.get('Origin'),mutation=True):return self.send_json({'error':'Use the private app'},403)
            if self.headers.get('Content-Type','').split(';')[0].strip()!='application/json':return self.send_json({'error':'Send JSON'},415)
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=65536:raise ValueError('Request empty or too large')
                data=json.loads(self.rfile.read(length))
                if not isinstance(data,dict):raise ValueError('Send an object')
                if path.endswith('/checks/quote'):
                    from sgp_pricing_intelligence import quick_quote
                    offered=quote_checks(store.report(),lab) if lab else []
                    if not any(c['jobId']==data.get('jobId') and c['ticketId']==data.get('ticketId') for c in offered):raise ValueError('This research price check expired; use a fresh displayed ticket')
                    result=quick_quote(data,lab.compatibility,lab,clock=lab.clock)
                    for key,raw in compatibility_rows(result['observation'],'research-requested'):store.append(raw,key)
                    return self.send_json(result,201)
                allowed={'requestId','book','legs','american','terms','allLegsAccepted','quoteNeedsCheck','supersedes','quoteBasis','promotionTermsConfirmed'}
                if set(data)-allowed or data.get('allLegsAccepted') is not True or data.get('quoteNeedsCheck'):raise ValueError('Confirm this exact pre-boost sportsbook quote includes every selection')
                request=str(uuid.UUID(str(data.get('requestId'))));key='manual:'+request;hash_=digest(data)
                old=store.get_source(key)
                if old:
                    if old['source_hash']!=hash_:raise ValueError('Use a new request ID for a correction')
                    return self.send_json({'observation':json.loads(old['payload']),'reused':True},200)
                now=stamp();raw={'book':data.get('book'),'legs':cache_identity(data.get('legs'),epoch(now)),'american':data.get('american'),'observedAt':now,'recordedAt':now,'sourceType':'user-observation','sampleOrigin':'user-selected','allLegsAccepted':True,'status':'accepted','quoteBasis':data.get('quoteBasis','pre-boost'),'terms':data.get('terms') or {},'promotionTermsConfirmed':data.get('promotionTermsConfirmed') is True}
                if data.get('supersedes'):
                    with store.db() as db:parent=db.execute('SELECT source_key FROM pricing_observations WHERE id=?',(data['supersedes'],)).fetchone()
                    if not parent:raise ValueError('Correction target unavailable')
                    raw['supersedesSourceKey']=parent['source_key']
                # Preserve poor individual-price coverage; reject malformed actual contracts/quote.
                from pricing_dataset import normalize
                checked=normalize(raw,now)
                if any(c in checked['issues'] for c in ('invalid-or-mixed-contracts','ticket-identity-mismatch','missing-quote-time','future-quote-time','invalid-or-unrecoverable-quote')):raise ValueError('Cannot save checked pregame quote: '+', '.join(checked['issues']))
                return self.send_json({'observation':store.append(raw,key,request_hash=hash_)},201)
            except (ValueError,TypeError,KeyError) as e:return self.send_json({'error':str(e)},400)
            except (OSError,sqlite3.Error,RuntimeError):return self.send_json({'error':'Pricing evidence could not save; retry the same request'},503)
        def send_json(self,payload,status=200):
            path=urlsplit(self.path).path
            if status<300 and isinstance(payload,dict):
                converted=[]
                if path in ('/api/parlay/quote','/api/parlay/feedback','/api/parlay/automatic/quote','/api/parlay/automatic/feedback') and payload.get('observation'):converted=compatibility_rows(payload['observation'],'optimizer-generated')
                elif path in ('/api/bets','/api/bets/import') and payload.get('bet'):converted=[wager_row(payload['bet'])]
                try:
                    for key,raw in converted:store.append(raw,key)
                except (OSError,sqlite3.Error,ValueError,TypeError,KeyError):
                    payload={**payload,'researchWarning':'Original save succeeded. Pricing evidence is awaiting automatic recovery.'}
            return super().send_json(payload,status)
    PricingHandler.pricing=store;PricingHandler.pricing_archive=archive
    return PricingHandler
