"""Private additive routes; no changes to existing scheduler or model wiring."""
import json
from datetime import datetime,timezone
from urllib.parse import urlsplit
from access_policy import allowed_request
from betlog import instant
from slate_boost import SlateBoostService

def attach_boost(base,parlay,root,research):
    def guard():
        if parlay.active or getattr(base,'advisor',None) and base.advisor.active:return 'An interactive search is running.'
        if research:
            h=research.health
            if h.get('error') or research.active_id or h.get('status') in ('stopped','standby','starting') or not research.state.owns(research.owner):return 'Scheduled collection is active or recovering.'
            if h.get('nextWindow') and (instant(h['nextWindow'])-datetime.now(timezone.utc)).total_seconds()<180:return 'A scheduled collection is due shortly.'
        return None
    service=SlateBoostService(parlay,root/'data/slate_boost.sqlite3',guard=guard,autostart=True)
    class BoostHandler(base):
        def do_GET(self):
            path=urlsplit(self.path).path
            if path!='/api/slate-boost':return super().do_GET()
            if not allowed_request(self.headers.get('Host','')):return self.send_json({'error':'Open the private app'},403)
            try:return self.send_json(service.report())
            except (ValueError,RuntimeError,OSError) as e:return self.send_json({'error':str(e)},503)
        def do_POST(self):
            path=urlsplit(self.path).path
            if not path.startswith('/api/slate-boost/'):
                if path in ('/api/parlay/optimize','/api/parlay/advisor') and service.active and not (path=='/api/parlay/advisor' and getattr(base,'advisor',None) and base.advisor.cache_only):return self.send_json({'error':'Background boost evaluation is finishing; retry shortly.'},429)
                return super().do_POST()
            if not allowed_request(self.headers.get('Host',''),self.headers.get('Origin'),mutation=True):return self.send_json({'error':'Open boost settings in the private app'},403)
            if self.headers.get('Content-Type','').split(';')[0].strip()!='application/json':return self.send_json({'error':'Send JSON'},415)
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=32768:raise ValueError('Invalid boost request size')
                data=json.loads(self.rfile.read(n))
                if not isinstance(data,dict):raise ValueError('Send a JSON object')
                if path=='/api/slate-boost/promotions':return self.send_json(service.save(data))
                fields={'promotionId','version','requestId'} if path.endswith('/use') else {'evaluationId','american','allLegsAccepted'} if path.endswith('/quote') else {'evaluationId'}
                if set(data)!=fields:raise ValueError('Invalid boost action fields')
                if path=='/api/slate-boost/use':return self.send_json(service.use(data))
                if path=='/api/slate-boost/verify':return self.send_json(service.verify(data['evaluationId']))
                if path=='/api/slate-boost/quote':return self.send_json(service.save_quote(data))
                if path=='/api/slate-boost/quote-status':return self.send_json(service.quote_status(data['evaluationId']))
                return self.send_json({'error':'Unknown boost action'},404)
            except BlockingIOError as e:return self.send_json({'error':str(e)},429)
            except (ValueError,TypeError) as e:return self.send_json({'error':str(e)},400)
            except KeyError:return self.send_json({'error':'Boost record not found'},404)
            except (RuntimeError,OSError) as e:return self.send_json({'error':str(e)},503)
    BoostHandler.boost=service
    return BoostHandler
