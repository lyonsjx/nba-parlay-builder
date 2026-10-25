"""Additive private pregame evidence wiring; frozen shadow inputs stay unchanged."""
from urllib.parse import urlsplit
from access_policy import allowed_request
from pregame_intelligence import PregameService

def attach_pregame(base,root,parlay,research,roster_loader,log_reader):
 service=PregameService(root,roster_loader,log_reader)
 parlay.context=service.annotate
 if hasattr(base,'advisor'):
  base.advisor.discovery.context=service.annotate
 if research:research.pregame_refresh=service.request
 class PregameHandler(base):
  def do_GET(self):
   if urlsplit(self.path).path!='/api/pregame':return super().do_GET()
   if not allowed_request(self.headers.get('Host','')):return self.send_json({'error':'Open pregame intelligence from the private app'},403)
   try:service.request(parlay.schedule())
   except Exception:pass
   return self.send_json(service.report())
  def send_json(self,payload,status=200):
   # Decorate only the live general market response, never journals or archived
   # shadow/health endpoints. Every original market row is retained.
   if urlsplit(self.path).path in ('/api/points-board','/api/prop-board') and isinstance(payload,dict) and payload.get('game'):
    try:
     service.request({'games':[payload['game']]})
     payload={**payload,'rows':[service.annotate(r,payload['game']) for r in payload.get('rows',[])]}
    except Exception:pass
   return super().send_json(payload,status)
 PregameHandler.pregame=service
 return PregameHandler
