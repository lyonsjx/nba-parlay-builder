"""Transport-only compression. API values and freshness headers are unchanged."""
import gzip

def accepts_gzip(value):
    for item in str(value or '').lower().split(','):
        parts=[p.strip() for p in item.split(';')]
        if parts[0]!='gzip':continue
        quality=next((p[2:] for p in parts[1:] if p.startswith('q=')),'1')
        try:return float(quality)>0
        except ValueError:return False
    return False

def compressed(raw,accept):
    if len(raw)<1024 or not accepts_gzip(accept):return raw,None
    packed=gzip.compress(raw,compresslevel=4,mtime=0)
    return (packed,'gzip') if len(packed)<len(raw) else (raw,None)

def send_json(handler,payload,status=200):
    import json
    raw=json.dumps(payload,allow_nan=False).encode()
    data,encoding=compressed(raw,handler.headers.get('Accept-Encoding'))
    handler.send_response(status)
    handler.send_header('Content-Type','application/json; charset=utf-8')
    handler.send_header('Cache-Control','no-store')
    handler.send_header('Vary','Accept-Encoding')
    if encoding:handler.send_header('Content-Encoding',encoding)
    handler.send_header('Content-Length',str(len(data)))
    handler.send_header('X-Content-Type-Options','nosniff')
    handler.end_headers();handler.wfile.write(data)
