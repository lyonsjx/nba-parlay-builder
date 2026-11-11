"""Bounded boot-time network wait; the application retains its own retry policy."""
import json,subprocess,time

def ready():
 try:
  services=subprocess.run(['systemctl','is-active','NetworkManager.service','tailscaled.service'],capture_output=True,text=True,timeout=5)
  tail=subprocess.run(['tailscale','status','--json'],capture_output=True,text=True,timeout=5)
  state=json.loads(tail.stdout)
  return services.returncode==0 and tail.returncode==0 and state.get('BackendState')=='Running' and bool(state.get('Self',{}).get('Online'))
 except (OSError,ValueError,subprocess.TimeoutExpired):return False

def wait(probe=ready,seconds=60,interval=3):
 deadline=time.monotonic()+seconds
 while True:
  if probe():print('<6>COURTSIDE network ready: NetworkManager and Tailscale active',flush=True);return True
  remaining=deadline-time.monotonic()
  if remaining<=0:
   print('<4>COURTSIDE network not ready after bounded wait; starting backend with its existing schedule/feed retries',flush=True);return False
  time.sleep(min(interval,remaining))
if __name__=='__main__':wait()
