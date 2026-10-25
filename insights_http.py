"""Read-only private insight endpoint. No mutation or maintenance hook."""
from urllib.parse import urlsplit
from access_policy import allowed_request
from insights import Insights

def attach_insights(base,root,health=None,research=None):
 def status():
  if not research:return {}
  return {**research.health,'status':research.health.get('status') if research.thread and research.thread.is_alive() else 'stopped','activeJob':research.active_id,'leaseOwned':research.state.owns(research.owner)}
 service=Insights(root,operations=status)
 class InsightHandler(base):
  def do_GET(self):
   if urlsplit(self.path).path!='/api/insights':return super().do_GET()
   if not allowed_request(self.headers.get('Host','')):return self.send_json({'error':'Open Intelligence from the private app'},403)
   return self.send_json(service.report())
 InsightHandler.insights=service
 return InsightHandler
